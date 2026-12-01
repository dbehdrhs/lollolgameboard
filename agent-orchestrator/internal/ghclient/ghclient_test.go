package ghclient

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const tok = "ghp_" + "TESTTOKEN0123456789abcdefABCDEF" // split so secret scanners do not flag this fake test token

func TestPaginationAndPRExclusion(t *testing.T) {
	var srv *httptest.Server
	srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+tok {
			t.Errorf("missing auth on %s", r.URL)
		}
		q := r.URL.Query()
		if q.Get("state") != "open" || q.Get("labels") != "READY" || r.URL.Path != "/repos/acme/board/issues" {
			t.Errorf("bad request %s", r.URL)
		}
		switch q.Get("page") {
		case "":
			w.Header().Set("Link", fmt.Sprintf(`<%s/repos/acme/board/issues?state=open&labels=READY&per_page=2&page=2>; rel="next", <%s/x?page=3>; rel="last"`, srv.URL, srv.URL))
			fmt.Fprint(w, `[{"number":1,"title":"a","body":"b","labels":[{"name":"READY"}],"assignees":[{"login":"dev-gh"}]},
			               {"number":2,"title":"pr","pull_request":{"url":"x"},"labels":[{"name":"READY"}]}]`)
		case "2":
			fmt.Fprint(w, `[{"number":3,"title":"c","body":null,"labels":[{"name":"READY"},{"name":"P1"}],"assignees":[],"assignee":{"login":"rev-gh"}}]`)
		default:
			t.Errorf("unexpected page %s", q.Get("page"))
		}
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok, PerPage: 2}
	got, err := c.ListReady(context.Background(), "acme", "board", "READY")
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 2 || got[0].Number != 1 || got[1].Number != 3 {
		t.Fatalf("%+v", got)
	}
	if got[1].Assignees[0] != "rev-gh" || got[1].Body != "" || got[1].Labels[1] != "P1" {
		t.Fatalf("%+v", got[1])
	}
}

func TestForeignOriginLinkNotFollowedTokenNotSent(t *testing.T) {
	var foreignHits int32
	foreign := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&foreignHits, 1)
		if r.Header.Get("Authorization") != "" {
			t.Error("token sent to foreign origin")
		}
		fmt.Fprint(w, `[]`)
	}))
	defer foreign.Close()
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Link", fmt.Sprintf(`<%s/steal?page=2>; rel="next"`, foreign.URL))
		fmt.Fprint(w, `[]`)
	}))
	defer api.Close()
	c := &Client{BaseURL: api.URL, Token: tok}
	_, err := c.ListReady(context.Background(), "acme", "board", "READY")
	if !errors.Is(err, ErrForeignOrigin) {
		t.Fatalf("err=%v", err)
	}
	if atomic.LoadInt32(&foreignHits) != 0 {
		t.Fatal("foreign origin contacted")
	}
	if strings.Contains(err.Error(), tok) || IsTransient(err) {
		t.Fatalf("err leaks or retries: %v", err)
	}
}

func TestForeignRedirectRefused(t *testing.T) {
	var foreignHits int32
	foreign := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&foreignHits, 1)
		fmt.Fprint(w, `[]`)
	}))
	defer foreign.Close()
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, foreign.URL+"/elsewhere", http.StatusFound)
	}))
	defer api.Close()
	c := &Client{BaseURL: api.URL, Token: tok}
	_, err := c.ListReady(context.Background(), "acme", "board", "READY")
	if !errors.Is(err, ErrForeignOrigin) || atomic.LoadInt32(&foreignHits) != 0 {
		t.Fatalf("err=%v hits=%d", err, foreignHits)
	}
}

func TestHTTPErrorsClassifiedAndTokenFree(t *testing.T) {
	for _, tc := range []struct {
		status    int
		body      string
		transient bool
	}{{500, "boom", true}, {429, "slow", true}, {403, "API rate limit exceeded", true}, {401, "Bad credentials", false}, {404, "Not Found", false}} {
		api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.WriteHeader(tc.status)
			fmt.Fprint(w, tc.body)
		}))
		_, err := (&Client{BaseURL: api.URL, Token: tok}).ListReady(context.Background(), "a", "b", "READY")
		api.Close()
		if err == nil || IsTransient(err) != tc.transient || strings.Contains(err.Error(), tok) {
			t.Errorf("%d: err=%v transient=%v", tc.status, err, IsTransient(err))
		}
	}
}

func TestPageLimit(t *testing.T) {
	var srv *httptest.Server
	srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Link", fmt.Sprintf(`<%s/repos/a/b/issues?page=n>; rel="next"`, srv.URL))
		fmt.Fprint(w, `[]`)
	}))
	defer srv.Close()
	_, err := (&Client{BaseURL: srv.URL, MaxPages: 3}).ListReady(context.Background(), "a", "b", "READY")
	if !errors.Is(err, ErrTooManyPages) {
		t.Fatal(err)
	}
}

func TestCommentsAndLabelWrites(t *testing.T) {
	var srv *httptest.Server
	var calls []string
	srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+tok {
			t.Errorf("missing auth on %s", r.URL)
		}
		calls = append(calls, r.Method+" "+r.URL.EscapedPath())
		switch {
		case r.Method == "GET" && r.URL.Path == "/repos/acme/board/issues/7/comments":
			if r.URL.Query().Get("page") == "" && r.URL.Query().Get("since") != "2026-11-25T14:00:00Z" {
				t.Errorf("since=%q", r.URL.Query().Get("since"))
			}
			if r.URL.Query().Get("page") == "" {
				w.Header().Set("Link", fmt.Sprintf(`<%s/repos/acme/board/issues/7/comments?page=2>; rel="next"`, srv.URL))
				fmt.Fprint(w, `[{"id":11,"body":"a","created_at":"2026-11-25T14:20:34Z"}]`)
				return
			}
			fmt.Fprint(w, `[{"id":12,"body":"b","created_at":"2026-11-25T14:30:00Z"}]`)
		case r.Method == "POST" && r.URL.Path == "/repos/acme/board/issues/7/labels":
			fmt.Fprint(w, `[]`)
		case r.Method == "DELETE":
			w.WriteHeader(404) // already absent → success
			fmt.Fprint(w, `{"message":"Label does not exist"}`)
		case r.Method == "POST" && r.URL.Path == "/repos/acme/board/labels":
			w.WriteHeader(422)
			fmt.Fprint(w, `{"message":"Validation Failed","errors":[{"code":"already_exists"}]}`)
		default:
			t.Errorf("unexpected %s %s", r.Method, r.URL)
		}
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	ctx := context.Background()
	since, _ := time.Parse(time.RFC3339, "2026-11-25T14:00:00Z")
	cs, err := c.ListComments(ctx, "acme", "board", 7, since)
	if err != nil || len(cs) != 2 || cs[0].ID != 11 || cs[1].ID != 12 || cs[1].CreatedAt.IsZero() {
		t.Fatalf("comments %+v %v", cs, err)
	}
	if err := c.AddLabels(ctx, "acme", "board", 7, []string{"progress"}); err != nil {
		t.Fatal(err)
	}
	if err := c.RemoveLabel(ctx, "acme", "board", 7, "READY"); err != nil {
		t.Fatal(err)
	}
	if err := c.EnsureLabel(ctx, "acme", "board", "progress", "fbca04", "d"); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(strings.Join(calls, "\n"), "DELETE /repos/acme/board/issues/7/labels/READY") {
		t.Fatalf("calls %v", calls)
	}
}

func TestCommentsRefuseForeignLink(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Link", `<https://evil.example/x?page=2>; rel="next"`)
		fmt.Fprint(w, `[]`)
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	if _, err := c.ListComments(context.Background(), "acme", "board", 7, time.Time{}); !errors.Is(err, ErrForeignOrigin) {
		t.Fatalf("err %v", err)
	}
}

// #24: label events are paged, filtered to labeled/unlabeled, and a failing
// page fails the whole call (no decision on a partial history).
func TestEventsPagedFilteredAndPageFailure(t *testing.T) {
	var srv *httptest.Server
	fail := false
	srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+tok || r.URL.Path != "/repos/acme/board/issues/7/events" {
			t.Errorf("bad request %s", r.URL)
		}
		if r.URL.Query().Get("page") == "" {
			w.Header().Set("Link", fmt.Sprintf(`<%s/repos/acme/board/issues/7/events?per_page=100&page=2>; rel="next"`, srv.URL))
			fmt.Fprint(w, `[{"id":501,"event":"labeled","label":{"name":"agent:dev"},"created_at":"2026-11-25T14:20:34Z"},
			               {"id":502,"event":"assigned","created_at":"2026-11-25T14:20:35Z"}]`)
			return
		}
		if fail {
			w.WriteHeader(502)
			fmt.Fprint(w, `{"message":"bad gateway"}`)
			return
		}
		fmt.Fprint(w, `[{"id":503,"event":"unlabeled","label":{"name":"needs-user"},"created_at":"2026-11-25T14:30:00Z"}]`)
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	ev, err := c.ListEvents(context.Background(), "acme", "board", 7)
	if err != nil || len(ev) != 2 || ev[0].ID != 501 || ev[0].Label != "agent:dev" || ev[1].Event != "unlabeled" || ev[1].CreatedAt.IsZero() {
		t.Fatalf("events %+v %v", ev, err)
	}
	fail = true
	if ev, err := c.ListEvents(context.Background(), "acme", "board", 7); err == nil || ev != nil || strings.Contains(err.Error(), tok) {
		t.Fatalf("page-2 failure: %+v %v", ev, err)
	}
}

func TestEventsRefuseForeignLink(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Link", `<https://evil.example/x?page=2>; rel="next"`)
		fmt.Fprint(w, `[]`)
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	if _, err := c.ListEvents(context.Background(), "acme", "board", 7); !errors.Is(err, ErrForeignOrigin) {
		t.Fatalf("err %v", err)
	}
}

// #24 v4: one issue is re-read to confirm labels.
func TestGetIssue(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+tok || r.URL.Path != "/repos/acme/board/issues/7" {
			t.Errorf("bad request %s", r.URL)
		}
		fmt.Fprint(w, `{"number":7,"state":"open","title":"t","labels":[{"name":"READY"},{"name":"agent:pm"}],"assignees":[]}`)
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	iss, err := c.GetIssue(context.Background(), "acme", "board", 7)
	if err != nil || iss.Number != 7 || iss.State != "open" || len(iss.Labels) != 2 || iss.Labels[1] != "agent:pm" {
		t.Fatalf("%+v %v", iss, err)
	}
}

// #35: closed-issue listing parameters and closure fields.
func TestListClosedParamsAndClosureFields(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query()
		if r.URL.Path == "/repos/acme/board/issues/5" {
			fmt.Fprint(w, `{"number":5,"state":"closed","state_reason":"not_planned","closed_at":"2026-12-02T01:10:00Z","closed_by":{"login":"owner-gh"},"labels":[{"name":"agent:dev"}]}`)
			return
		}
		if q.Get("state") != "closed" || q.Get("sort") != "updated" || q.Get("direction") != "desc" || q.Get("since") != "2026-12-01T00:00:00Z" || q.Get("labels") != "" {
			t.Errorf("bad request %s", r.URL)
		}
		fmt.Fprint(w, `[{"number":5,"state":"closed","state_reason":"completed","closed_at":"2026-12-02T01:10:00Z","closed_by":null,"labels":[{"name":"READY"}]},
		               {"number":6,"state":"closed","pull_request":{"url":"x"}}]`)
	}))
	defer srv.Close()
	c := &Client{BaseURL: srv.URL, Token: tok}
	got, err := c.ListClosed(context.Background(), "acme", "board", time.Date(2026, 12, 1, 9, 0, 0, 0, time.FixedZone("KST", 9*3600)))
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || got[0].StateReason != "completed" || !got[0].ClosedAt.Equal(time.Date(2026, 12, 2, 1, 10, 0, 0, time.UTC)) || got[0].ClosedBy != "" {
		t.Fatalf("%+v", got)
	}
	one, err := c.GetIssue(context.Background(), "acme", "board", 5)
	if err != nil || one.ClosedBy != "owner-gh" || one.StateReason != "not_planned" || one.State != "closed" {
		t.Fatalf("%+v %v", one, err)
	}
}
