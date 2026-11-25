package ghclient

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// Comment is the subset of an issue comment the round logic needs.
type Comment struct {
	ID        int64
	Body      string
	CreatedAt time.Time
}

// CommentLister lists issue comments updated at or after since (zero = all).
type CommentLister interface {
	ListComments(ctx context.Context, owner, repo string, number int, since time.Time) ([]Comment, error)
}

// LabelWriter changes issue labels. Only the label-sync path uses it, with
// the separate write token (config write_token_env).
type LabelWriter interface {
	AddLabels(ctx context.Context, owner, repo string, number int, labels []string) error
	RemoveLabel(ctx context.Context, owner, repo string, number int, label string) error
	// EnsureLabel creates the repository label if it does not exist yet.
	EnsureLabel(ctx context.Context, owner, repo, name, color, description string) error
}

type apiComment struct {
	ID        int64     `json:"id"`
	Body      string    `json:"body"`
	CreatedAt time.Time `json:"created_at"`
}

// ListComments pages through an issue's comments (same-origin links only).
func (c *Client) ListComments(ctx context.Context, owner, repo string, number int, since time.Time) ([]Comment, error) {
	base, err := c.base()
	if err != nil {
		return nil, err
	}
	q := url.Values{}
	q.Set("per_page", "100")
	if !since.IsZero() {
		q.Set("since", since.UTC().Format(time.RFC3339))
	}
	next := fmt.Sprintf("%s/repos/%s/%s/issues/%d/comments?%s", strings.TrimRight(c.BaseURL, "/"),
		url.PathEscape(owner), url.PathEscape(repo), number, q.Encode())
	maxPages := c.MaxPages
	if maxPages <= 0 {
		maxPages = 50
	}
	var out []Comment
	for page := 0; next != ""; page++ {
		if page >= maxPages {
			return nil, ErrTooManyPages
		}
		if !sameOrigin(base, next) {
			return nil, fmt.Errorf("%w: %s", ErrForeignOrigin, redactQuery(next))
		}
		var items []apiComment
		link, err := c.call(ctx, base, http.MethodGet, next, nil, &items)
		if err != nil {
			return nil, err
		}
		for _, it := range items {
			out = append(out, Comment{ID: it.ID, Body: it.Body, CreatedAt: it.CreatedAt})
		}
		next = ""
		if m := nextLinkRe.FindStringSubmatch(link); m != nil {
			next = m[1]
		}
	}
	return out, nil
}

// AddLabels adds labels to an issue (existing labels are kept).
func (c *Client) AddLabels(ctx context.Context, owner, repo string, number int, labels []string) error {
	base, err := c.base()
	if err != nil {
		return err
	}
	u := fmt.Sprintf("%s/repos/%s/%s/issues/%d/labels", strings.TrimRight(c.BaseURL, "/"), url.PathEscape(owner), url.PathEscape(repo), number)
	_, err = c.call(ctx, base, http.MethodPost, u, map[string][]string{"labels": labels}, nil)
	return err
}

// RemoveLabel removes one label; a label that is already absent is success.
func (c *Client) RemoveLabel(ctx context.Context, owner, repo string, number int, label string) error {
	base, err := c.base()
	if err != nil {
		return err
	}
	u := fmt.Sprintf("%s/repos/%s/%s/issues/%d/labels/%s", strings.TrimRight(c.BaseURL, "/"), url.PathEscape(owner), url.PathEscape(repo), number, url.PathEscape(label))
	_, err = c.call(ctx, base, http.MethodDelete, u, nil, nil)
	var he *HTTPError
	if errors.As(err, &he) && he.Status == http.StatusNotFound {
		return nil
	}
	return err
}

// EnsureLabel creates the label; "already exists" (422) is success.
func (c *Client) EnsureLabel(ctx context.Context, owner, repo, name, color, description string) error {
	base, err := c.base()
	if err != nil {
		return err
	}
	u := fmt.Sprintf("%s/repos/%s/%s/labels", strings.TrimRight(c.BaseURL, "/"), url.PathEscape(owner), url.PathEscape(repo))
	_, err = c.call(ctx, base, http.MethodPost, u, map[string]string{"name": name, "color": color, "description": description}, nil)
	var he *HTTPError
	if errors.As(err, &he) && he.Status == http.StatusUnprocessableEntity && strings.Contains(he.Body, "already_exists") {
		return nil
	}
	return err
}

func (c *Client) base() (*url.URL, error) {
	base, err := url.Parse(strings.TrimRight(c.BaseURL, "/"))
	if err != nil || base.Scheme == "" || base.Host == "" {
		return nil, fmt.Errorf("github: invalid base URL %q", c.BaseURL)
	}
	return base, nil
}

// call sends one request to the API origin and decodes a JSON response into
// out (when non-nil). It returns the Link header.
func (c *Client) call(ctx context.Context, base *url.URL, method, u string, in, out any) (string, error) {
	var body io.Reader
	if in != nil {
		b, err := json.Marshal(in)
		if err != nil {
			return "", err
		}
		body = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, u, body)
	if err != nil {
		return "", err
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	req.Header.Set("User-Agent", "agent-orchestrator")
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	hc := &http.Client{Timeout: 20 * time.Second}
	if c.HTTP != nil {
		cp := *c.HTTP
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
		return "", fmt.Errorf("github request: %w", err)
	}
	defer resp.Body.Close()
	rb, err := io.ReadAll(io.LimitReader(resp.Body, 32<<20))
	if err != nil {
		return "", fmt.Errorf("github read: %w", err)
	}
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		snippet := string(rb)
		if len(snippet) > 300 {
			snippet = snippet[:300]
		}
		return "", &HTTPError{Status: resp.StatusCode, Body: snippet}
	}
	if out != nil && len(bytes.TrimSpace(rb)) > 0 {
		if err := json.Unmarshal(rb, out); err != nil {
			return "", fmt.Errorf("github decode: %w", err)
		}
	}
	return resp.Header.Get("Link"), nil
}
