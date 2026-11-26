package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
)

// Client is a minimal GitHub REST client for the PM's issue writes.
// In DryRun mode, every non-GET request is printed to Out and not sent.
type Client struct {
	BaseURL string // e.g. https://api.github.com (no trailing slash)
	Repo    string // owner/repo
	Token   string // PM write token; never printed
	HTTP    *http.Client
	DryRun  bool
	Out     io.Writer
}

type Label struct {
	Name string `json:"name"`
}

type User struct {
	Login string `json:"login"`
}

type Issue struct {
	Number      int             `json:"number"`
	Title       string          `json:"title"`
	Body        string          `json:"body"`
	State       string          `json:"state"`
	HTMLURL     string          `json:"html_url"`
	Labels      []Label         `json:"labels"`
	Assignees   []User          `json:"assignees"`
	PullRequest json.RawMessage `json:"pull_request,omitempty"`
}

func (i Issue) LabelNames() []string {
	out := make([]string, 0, len(i.Labels))
	for _, l := range i.Labels {
		out = append(out, l.Name)
	}
	return out
}

func (i Issue) HasLabel(name string) bool {
	for _, l := range i.Labels {
		if sameLabel(l.Name, name) {
			return true
		}
	}
	return false
}

// APIError is a non-2xx response. Message is GitHub's message, truncated.
type APIError struct {
	Method, Path string
	Status       int
	Message      string
}

func (e *APIError) Error() string {
	return fmt.Sprintf("github %s %s: HTTP %d: %s", e.Method, e.Path, e.Status, e.Message)
}

func (c *Client) repoPath(suffix string) string {
	return "/repos/" + c.Repo + suffix
}

// redact removes the token from any string that might be shown to a person.
func (c *Client) redact(s string) string {
	if c.Token != "" {
		s = strings.ReplaceAll(s, c.Token, "[REDACTED]")
	}
	return s
}

// do sends one request. path is relative to BaseURL unless absolute is non-empty.
// Returns the response headers for pagination.
func (c *Client) do(ctx context.Context, method, path, absolute string, in, out any) (http.Header, error) {
	var body []byte
	if in != nil {
		b, err := json.Marshal(in)
		if err != nil {
			return nil, err
		}
		body = b
	}
	if c.DryRun && method != http.MethodGet {
		fmt.Fprintf(c.Out, "DRY-RUN %s %s %s\n", method, path, string(body))
		return nil, nil
	}
	target := c.BaseURL + path
	if absolute != "" {
		target = absolute
	}
	req, err := http.NewRequestWithContext(ctx, method, target, bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	req.Header.Set("User-Agent", "lollolfc-pm-tool")
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.Token != "" {
		req.Header.Set("Authorization", "Bearer "+c.Token)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return nil, fmt.Errorf("github %s %s: %s", method, path, c.redact(err.Error()))
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		var m struct {
			Message string `json:"message"`
		}
		_ = json.Unmarshal(raw, &m)
		msg := m.Message
		if msg == "" {
			msg = strings.TrimSpace(string(raw))
		}
		if len(msg) > 300 {
			msg = msg[:300] + "…"
		}
		return resp.Header, &APIError{Method: method, Path: path, Status: resp.StatusCode, Message: c.redact(msg)}
	}
	if out != nil && len(raw) > 0 {
		if err := json.Unmarshal(raw, out); err != nil {
			return resp.Header, fmt.Errorf("github %s %s: bad JSON: %v", method, path, err)
		}
	}
	return resp.Header, nil
}

// errForeignLink means GitHub pointed pagination at another host. We stop with an
// error rather than send the token there or silently return a partial list.
var errForeignLink = fmt.Errorf("pagination link points to another host; refusing to follow")

// nextLink returns the rel="next" URL from a Link header, or "" when there is none.
// It returns errForeignLink when the next link is not on BaseURL's scheme+host.
func (c *Client) nextLink(h http.Header) (string, error) {
	for _, part := range strings.Split(h.Get("Link"), ",") {
		segs := strings.Split(part, ";")
		if len(segs) < 2 {
			continue
		}
		isNext := false
		for _, s := range segs[1:] {
			if strings.TrimSpace(s) == `rel="next"` {
				isNext = true
			}
		}
		if !isNext {
			continue
		}
		u := strings.Trim(strings.TrimSpace(segs[0]), "<>")
		next, err1 := url.Parse(u)
		base, err2 := url.Parse(c.BaseURL)
		if err1 != nil || err2 != nil || next.Scheme != base.Scheme || next.Host != base.Host {
			return "", errForeignLink
		}
		return u, nil
	}
	return "", nil
}

func (c *Client) GetIssue(ctx context.Context, n int) (Issue, error) {
	var is Issue
	_, err := c.do(ctx, http.MethodGet, c.repoPath(fmt.Sprintf("/issues/%d", n)), "", nil, &is)
	return is, err
}

// ListAllIssues lists open and closed issues (PRs excluded), following pagination
// up to maxPages pages.
func (c *Client) ListAllIssues(ctx context.Context, maxPages int) ([]Issue, error) {
	var all []Issue
	path := c.repoPath("/issues?state=all&per_page=100")
	abs := ""
	for page := 0; page < maxPages; page++ {
		var batch []Issue
		h, err := c.do(ctx, http.MethodGet, path, abs, nil, &batch)
		if err != nil {
			return nil, err
		}
		for _, is := range batch {
			if len(is.PullRequest) == 0 {
				all = append(all, is)
			}
		}
		next, err := c.nextLink(h)
		if err != nil {
			return nil, err
		}
		abs = next
		if abs == "" {
			return all, nil
		}
	}
	return all, fmt.Errorf("more than %d pages of issues; refusing to guess", maxPages)
}

type createReq struct {
	Title     string   `json:"title"`
	Body      string   `json:"body"`
	Assignees []string `json:"assignees,omitempty"`
	Labels    []string `json:"labels,omitempty"`
}

func (c *Client) CreateIssue(ctx context.Context, r createReq) (Issue, error) {
	var is Issue
	_, err := c.do(ctx, http.MethodPost, c.repoPath("/issues"), "", r, &is)
	return is, err
}

func (c *Client) SetAssignees(ctx context.Context, n int, logins []string) error {
	_, err := c.do(ctx, http.MethodPatch, c.repoPath(fmt.Sprintf("/issues/%d", n)), "", map[string][]string{"assignees": logins}, nil)
	return err
}

func (c *Client) AddLabels(ctx context.Context, n int, labels []string) error {
	_, err := c.do(ctx, http.MethodPost, c.repoPath(fmt.Sprintf("/issues/%d/labels", n)), "", map[string][]string{"labels": labels}, nil)
	return err
}

// RemoveLabel removes one label. A 404 (label not on the issue) is not an error.
func (c *Client) RemoveLabel(ctx context.Context, n int, label string) error {
	_, err := c.do(ctx, http.MethodDelete, c.repoPath(fmt.Sprintf("/issues/%d/labels/%s", n, url.PathEscape(label))), "", nil, nil)
	if ae, ok := err.(*APIError); ok && ae.Status == http.StatusNotFound {
		return nil
	}
	return err
}

type Comment struct {
	ID   int64  `json:"id"`
	Body string `json:"body"`
}

// ListComments lists an issue's comments, following pagination (same host only)
// up to maxPages pages.
func (c *Client) ListComments(ctx context.Context, n, maxPages int) ([]Comment, error) {
	var all []Comment
	path := c.repoPath(fmt.Sprintf("/issues/%d/comments?per_page=100", n))
	abs := ""
	for page := 0; page < maxPages; page++ {
		var batch []Comment
		h, err := c.do(ctx, http.MethodGet, path, abs, nil, &batch)
		if err != nil {
			return nil, err
		}
		all = append(all, batch...)
		next, err := c.nextLink(h)
		if err != nil {
			return nil, err
		}
		if next == "" {
			return all, nil
		}
		abs = next
	}
	return all, fmt.Errorf("more than %d pages of comments; refusing to guess", maxPages)
}

// AgentCommentMarker marks every comment this tool posts as an agent comment
// (#24). The orchestrator never counts such a comment as a user answer when
// it decides a needs-user resume.
const AgentCommentMarker = "<!-- agent-comment -->"

// withAgentMarker appends the agent marker once.
func withAgentMarker(body string) string {
	if strings.Contains(body, AgentCommentMarker) {
		return body
	}
	return strings.TrimRight(body, "\n") + "\n" + AgentCommentMarker + "\n"
}

// CreateComment posts a comment; the agent marker is always added.
func (c *Client) CreateComment(ctx context.Context, n int, body string) error {
	body = withAgentMarker(body)
	_, err := c.do(ctx, http.MethodPost, c.repoPath(fmt.Sprintf("/issues/%d/comments", n)), "", map[string]string{"body": body}, nil)
	return err
}
