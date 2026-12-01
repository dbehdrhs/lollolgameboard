// Package ghclient lists open issues carrying a label via the GitHub REST API.
// It is read-only: no method writes to GitHub.
package ghclient

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"
)

// Issue is the subset of a GitHub issue the orchestrator needs.
type Issue struct {
	Owner     string
	Repo      string
	Number    int
	Title     string
	Body      string
	HTMLURL   string
	Labels    []string
	Assignees []string
	UpdatedAt time.Time // informational only; never part of the idempotency key
	State     string    // "open" | "closed" (GetIssue only; ListReady lists open issues)
	// #35: closure details (closed issues only). StateReason is GitHub's
	// state_reason ("completed", "not_planned", ...). ClosedBy is filled by
	// GetIssue only; the issue list response does not carry it.
	StateReason string
	ClosedAt    time.Time
	ClosedBy    string
}

// Lister is the interface the core depends on (fakeable in tests).
type Lister interface {
	ListReady(ctx context.Context, owner, repo, label string) ([]Issue, error)
}

// HTTPError is a non-2xx response. Transient reports whether retrying may help.
type HTTPError struct {
	Status int
	Body   string
}

func (e *HTTPError) Error() string { return fmt.Sprintf("github: HTTP %d: %s", e.Status, e.Body) }

// Transient reports 5xx, 429 and 403 rate-limit responses.
func (e *HTTPError) Transient() bool {
	return e.Status >= 500 || e.Status == 429 || (e.Status == 403 && strings.Contains(strings.ToLower(e.Body), "rate limit"))
}

// IsTransient classifies any error from ListReady.
func IsTransient(err error) bool {
	var he *HTTPError
	if errors.As(err, &he) {
		return he.Transient()
	}
	return err != nil && !errors.Is(err, ErrTooManyPages) && !errors.Is(err, ErrForeignOrigin) // network, timeout, decode
}

// ErrForeignOrigin: a pagination link or redirect left the API origin.
var ErrForeignOrigin = errors.New("github: refusing to follow link to a different origin")

func sameOrigin(base *url.URL, raw string) bool {
	u, err := url.Parse(raw)
	if err != nil {
		return false
	}
	return strings.EqualFold(u.Scheme, base.Scheme) && strings.EqualFold(u.Host, base.Host)
}

func redactQuery(raw string) string {
	if u, err := url.Parse(raw); err == nil {
		u.RawQuery = ""
		u.User = nil
		return u.String()
	}
	return "<unparseable url>"
}

// ErrTooManyPages guards against a runaway Link chain.
var ErrTooManyPages = errors.New("github: page limit reached")

// Client is the real HTTP implementation.
type Client struct {
	BaseURL  string
	Token    string // value read from the env at startup; never logged
	HTTP     *http.Client
	MaxPages int
	PerPage  int
}

type apiIssue struct {
	Number      int             `json:"number"`
	State       string          `json:"state"`
	Title       string          `json:"title"`
	Body        *string         `json:"body"`
	HTMLURL     string          `json:"html_url"`
	UpdatedAt   time.Time       `json:"updated_at"`
	PullRequest json.RawMessage `json:"pull_request"`
	Labels      []struct {
		Name string `json:"name"`
	} `json:"labels"`
	Assignees []struct {
		Login string `json:"login"`
	} `json:"assignees"`
	Assignee *struct {
		Login string `json:"login"`
	} `json:"assignee"`
	StateReason *string    `json:"state_reason"`
	ClosedAt    *time.Time `json:"closed_at"`
	ClosedBy    *struct {
		Login string `json:"login"`
	} `json:"closed_by"`
}

var nextLinkRe = regexp.MustCompile(`<([^>]+)>\s*;\s*rel="next"`)

// ListReady pages through open issues with the label, excluding pull requests.
func (c *Client) ListReady(ctx context.Context, owner, repo, label string) ([]Issue, error) {
	q := url.Values{}
	q.Set("state", "open")
	q.Set("labels", label)
	return c.list(ctx, owner, repo, q)
}

// ClosedLister lists issues closed (updated) since a time (#35). One request
// per repo per poll replaces a per-issue read for every tracked entry.
type ClosedLister interface {
	ListClosed(ctx context.Context, owner, repo string, since time.Time) ([]Issue, error)
}

// ListClosed pages through closed issues updated at or after since (GitHub's
// `since` filters by updated_at), newest first, excluding pull requests.
func (c *Client) ListClosed(ctx context.Context, owner, repo string, since time.Time) ([]Issue, error) {
	q := url.Values{}
	q.Set("state", "closed")
	q.Set("sort", "updated")
	q.Set("direction", "desc")
	if !since.IsZero() {
		q.Set("since", since.UTC().Format(time.RFC3339))
	}
	return c.list(ctx, owner, repo, q)
}

func (c *Client) list(ctx context.Context, owner, repo string, q url.Values) ([]Issue, error) {
	per := c.PerPage
	if per <= 0 {
		per = 100
	}
	maxPages := c.MaxPages
	if maxPages <= 0 {
		maxPages = 50
	}
	q.Set("per_page", fmt.Sprint(per))
	base, err := url.Parse(strings.TrimRight(c.BaseURL, "/"))
	if err != nil || base.Scheme == "" || base.Host == "" {
		return nil, fmt.Errorf("github: invalid base URL %q", c.BaseURL)
	}
	next := fmt.Sprintf("%s/repos/%s/%s/issues?%s", strings.TrimRight(c.BaseURL, "/"),
		url.PathEscape(owner), url.PathEscape(repo), q.Encode())

	var out []Issue
	for page := 0; next != ""; page++ {
		if page >= maxPages {
			return nil, ErrTooManyPages
		}
		// The token is only ever sent to the configured API origin. A Link
		// header pointing elsewhere is refused, never followed.
		if !sameOrigin(base, next) {
			return nil, fmt.Errorf("%w: %s", ErrForeignOrigin, redactQuery(next))
		}
		items, link, err := c.get(ctx, base, next)
		if err != nil {
			return nil, err
		}
		for _, it := range items {
			if len(it.PullRequest) > 0 && string(it.PullRequest) != "null" {
				continue // the issues endpoint also returns PRs
			}
			out = append(out, it.toIssue(owner, repo))
		}
		next = ""
		if m := nextLinkRe.FindStringSubmatch(link); m != nil {
			next = m[1]
		}
	}
	return out, nil
}

func (c *Client) get(ctx context.Context, base *url.URL, u string) ([]apiIssue, string, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u, nil)
	if err != nil {
		return nil, "", err
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	req.Header.Set("User-Agent", "agent-orchestrator")
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	hc := &http.Client{Timeout: 20 * time.Second}
	if c.HTTP != nil {
		cp := *c.HTTP // copy so CheckRedirect does not mutate the caller's client
		hc = &cp
	}
	hc.CheckRedirect = func(r *http.Request, via []*http.Request) error {
		if len(via) >= 5 {
			return errors.New("github: too many redirects")
		}
		if !sameOrigin(base, r.URL.String()) {
			return fmt.Errorf("%w (redirect): %s", ErrForeignOrigin, redactQuery(r.URL.String()))
		}
		return nil
	}
	resp, err := hc.Do(req)
	if err != nil {
		// url.Error contains only the URL (no headers), so no token leaks here.
		return nil, "", fmt.Errorf("github request: %w", err)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 32<<20))
	if err != nil {
		return nil, "", fmt.Errorf("github read: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		snippet := string(body)
		if len(snippet) > 300 {
			snippet = snippet[:300]
		}
		return nil, "", &HTTPError{Status: resp.StatusCode, Body: snippet}
	}
	var items []apiIssue
	if err := json.Unmarshal(body, &items); err != nil {
		return nil, "", fmt.Errorf("github decode: %w", err)
	}
	return items, resp.Header.Get("Link"), nil
}

func (it apiIssue) toIssue(owner, repo string) Issue {
	iss := Issue{Owner: owner, Repo: repo, Number: it.Number, Title: it.Title,
		HTMLURL: it.HTMLURL, UpdatedAt: it.UpdatedAt, State: it.State}
	if it.StateReason != nil {
		iss.StateReason = *it.StateReason
	}
	if it.ClosedAt != nil {
		iss.ClosedAt = it.ClosedAt.UTC()
	}
	if it.ClosedBy != nil {
		iss.ClosedBy = it.ClosedBy.Login
	}
	if it.Body != nil {
		iss.Body = *it.Body
	}
	for _, l := range it.Labels {
		iss.Labels = append(iss.Labels, l.Name)
	}
	seen := map[string]bool{}
	for _, a := range it.Assignees {
		if !seen[a.Login] {
			seen[a.Login] = true
			iss.Assignees = append(iss.Assignees, a.Login)
		}
	}
	if it.Assignee != nil && !seen[it.Assignee.Login] {
		iss.Assignees = append(iss.Assignees, it.Assignee.Login)
	}
	return iss
}

// IssueGetter reads one issue (#24 v4: labels are confirmed right before a
// round is created, after the comments and events were read).
type IssueGetter interface {
	GetIssue(ctx context.Context, owner, repo string, number int) (Issue, error)
}

// GetIssue reads one issue from the API origin.
func (c *Client) GetIssue(ctx context.Context, owner, repo string, number int) (Issue, error) {
	base, err := c.base()
	if err != nil {
		return Issue{}, err
	}
	u := fmt.Sprintf("%s/repos/%s/%s/issues/%d", strings.TrimRight(c.BaseURL, "/"), url.PathEscape(owner), url.PathEscape(repo), number)
	var it apiIssue
	if _, err := c.call(ctx, base, http.MethodGet, u, nil, &it); err != nil {
		return Issue{}, err
	}
	return it.toIssue(owner, repo), nil
}
