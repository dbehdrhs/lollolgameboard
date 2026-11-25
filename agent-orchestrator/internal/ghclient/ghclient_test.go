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
