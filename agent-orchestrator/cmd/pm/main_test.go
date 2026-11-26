package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"sync"
	"testing"
)

const testToken = "ghp_TESTSECRET_0123456789"

const goodSpec = `## 목적
작전판 깜빡임을 줄인다.

## 완료 기준
- node --test 통과
- 3구간 선수 사라짐 0
`

// fakeGitHub is an in-memory GitHub issues API.
type fakeGitHub struct {
	mu          sync.Mutex
	t           *testing.T
	issues      map[int]*Issue
	next        int
	calls       []string // "METHOD path"
	pageSize    int      // for list pagination; 0 = all on one page
	failNext    int      // HTTP status to return once on the next request
	foreignNext bool     // list returns a rel=next link to another host
	comments    map[int][]Comment
	loseComment bool // store the next comment but answer 502 (lost response)
	failLabels  int  // fail the next N label writes with 500
	srv         *httptest.Server
}

func newFake(t *testing.T) *fakeGitHub {
	f := &fakeGitHub{t: t, issues: map[int]*Issue{}, next: 1}
	f.srv = httptest.NewServer(http.HandlerFunc(f.handle))
	t.Cleanup(f.srv.Close)
	return f
}

func (f *fakeGitHub) add(is Issue) {
	f.mu.Lock()
	defer f.mu.Unlock()
	is.Number = f.next
	if is.State == "" {
		is.State = "open"
	}
	f.next++
	c := is
	f.issues[is.Number] = &c
}

func (f *fakeGitHub) writes() []string {
	f.mu.Lock()
	defer f.mu.Unlock()
	var w []string
	for _, c := range f.calls {
		if !strings.HasPrefix(c, "GET ") {
			w = append(w, c)
		}
	}
	return w
}

func (f *fakeGitHub) handle(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.calls = append(f.calls, r.Method+" "+r.URL.Path)
	if got := r.Header.Get("Authorization"); got != "Bearer "+testToken {
		w.WriteHeader(401)
		fmt.Fprint(w, `{"message":"Bad credentials"}`)
		return
	}
	if f.failNext != 0 {
		code := f.failNext
		f.failNext = 0
		w.WriteHeader(code)
		// GitHub never echoes tokens, but make sure we would redact one anyway.
		fmt.Fprintf(w, `{"message":"boom %s"}`, testToken)
		return
	}
	const base = "/repos/o/r/issues"
	p := r.URL.Path
	switch {
	case r.Method == "GET" && p == base:
		var list []Issue
		for n := 1; n < f.next; n++ {
			if is, ok := f.issues[n]; ok {
				list = append(list, *is)
			}
		}
		if f.foreignNext {
			w.Header().Set("Link", `<https://evil.example/repos/o/r/issues?page=2>; rel="next"`)
		}
		if f.pageSize > 0 {
			page := 1
			fmt.Sscanf(r.URL.Query().Get("page"), "%d", &page)
			start := (page - 1) * f.pageSize
			end := start + f.pageSize
			if start > len(list) {
				start = len(list)
			}
			if end >= len(list) {
				end = len(list)
			} else {
				w.Header().Set("Link", fmt.Sprintf(`<%s%s?state=all&per_page=100&page=%d>; rel="next"`, f.srv.URL, base, page+1))
			}
			list = list[start:end]
		}
		json.NewEncoder(w).Encode(list)
	case r.Method == "POST" && p == base:
		var req createReq
		json.NewDecoder(r.Body).Decode(&req)
		is := Issue{Number: f.next, Title: req.Title, Body: req.Body, State: "open", HTMLURL: fmt.Sprintf("https://github.example/o/r/issues/%d", f.next)}
		for _, a := range req.Assignees {
			is.Assignees = append(is.Assignees, User{Login: a})
		}
		for _, l := range req.Labels {
			is.Labels = append(is.Labels, Label{Name: l})
		}
		f.issues[f.next] = &is
		f.next++
		w.WriteHeader(201)
		json.NewEncoder(w).Encode(is)
	default:
		var n int
		var rest string
		if _, err := fmt.Sscanf(strings.TrimPrefix(p, base+"/"), "%d", &n); err != nil {
			w.WriteHeader(404)
			return
		}
		rest = strings.TrimPrefix(strings.TrimPrefix(p, base+"/"), fmt.Sprint(n))
		is, ok := f.issues[n]
		if !ok {
			w.WriteHeader(404)
			fmt.Fprint(w, `{"message":"Not Found"}`)
			return
		}
		switch {
		case r.Method == "GET" && rest == "":
			json.NewEncoder(w).Encode(is)
		case r.Method == "PATCH" && rest == "":
			var m map[string][]string
			json.NewDecoder(r.Body).Decode(&m)
			is.Assignees = nil
			for _, a := range m["assignees"] {
				is.Assignees = append(is.Assignees, User{Login: a})
			}
			json.NewEncoder(w).Encode(is)
		case rest == "/comments" && r.Method == "GET":
			json.NewEncoder(w).Encode(f.comments[n])
		case rest == "/comments" && r.Method == "POST":
			var m map[string]string
			json.NewDecoder(r.Body).Decode(&m)
			if f.comments == nil {
				f.comments = map[int][]Comment{}
			}
			f.comments[n] = append(f.comments[n], Comment{ID: int64(len(f.comments[n]) + 1), Body: m["body"]})
			if f.loseComment {
				f.loseComment = false
				w.WriteHeader(502)
				return
			}
			w.WriteHeader(201)
			fmt.Fprint(w, `{}`)
		case f.failLabels > 0 && strings.HasPrefix(rest, "/labels"):
			f.failLabels--
			w.WriteHeader(500)
			fmt.Fprint(w, `{"message":"label boom"}`)
		case r.Method == "POST" && rest == "/labels":
			var m map[string][]string
			json.NewDecoder(r.Body).Decode(&m)
			for _, l := range m["labels"] {
				if !is.HasLabel(l) {
					is.Labels = append(is.Labels, Label{Name: l})
				}
			}
			json.NewEncoder(w).Encode(is.Labels)
		case r.Method == "DELETE" && strings.HasPrefix(rest, "/labels/"):
			name := strings.TrimPrefix(rest, "/labels/")
			kept := is.Labels[:0]
			found := false
			for _, l := range is.Labels {
				if l.Name == name {
					found = true
					continue
				}
				kept = append(kept, l)
			}
			is.Labels = kept
			if !found {
				w.WriteHeader(404)
				fmt.Fprint(w, `{"message":"Label does not exist"}`)
				return
			}
			json.NewEncoder(w).Encode(is.Labels)
		default:
			w.WriteHeader(404)
		}
	}
}

type result struct {
	code           int
	stdout, stderr string
}

func (f *fakeGitHub) run(t *testing.T, args ...string) result {
	t.Helper()
	env := map[string]string{"GITHUB_PM_TOKEN": testToken}
	files := map[string]string{"spec.md": goodSpec, "bad.md": "## 목적\n뭔가\n"}
	var out, errb bytes.Buffer
	full := append([]string{args[0], "--repo", "o/r", "--api", f.srv.URL}, args[1:]...)
	code := run(full, func(k string) string { return env[k] }, func(p string) ([]byte, error) {
		if s, ok := files[p]; ok {
			return []byte(s), nil
		}
		return nil, os.ErrNotExist
	}, &out, &errb)
	r := result{code, out.String(), errb.String()}
	if strings.Contains(r.stdout+r.stderr, testToken) {
		t.Fatalf("token leaked in output: %q %q", r.stdout, r.stderr)
	}
	return r
}

func TestCreateDryRunSendsNoWrites(t *testing.T) {
	f := newFake(t)
	r := f.run(t, "create", "--title", "깜빡임", "--spec", "spec.md", "--assignee", "dev-user", "--priority", "P1", "--ready")
	if r.code != exitOK {
		t.Fatalf("code %d stderr %s", r.code, r.stderr)
	}
	if w := f.writes(); len(w) != 0 {
		t.Fatalf("dry-run made writes: %v", w)
	}
	if !strings.Contains(r.stdout, "DRY-RUN POST /repos/o/r/issues") || !strings.Contains(r.stdout, `"READY"`) {
		t.Fatalf("dry-run output missing plan: %s", r.stdout)
	}
}

func TestCreateApplyAndDuplicateGuard(t *testing.T) {
	f := newFake(t)
	r := f.run(t, "create", "--apply", "--title", "깜빡임", "--spec", "spec.md", "--assignee", "dev-user", "--priority", "P1", "--ready")
	if r.code != exitOK || !strings.Contains(r.stdout, "만듦: #1") {
		t.Fatalf("create: code %d out %s err %s", r.code, r.stdout, r.stderr)
	}
	is := f.issues[1]
	if !is.HasLabel("READY") || !is.HasLabel("P1") || len(is.Assignees) != 1 || !strings.Contains(is.Body, "pm-spec-id:") {
		t.Fatalf("issue not as requested: %+v", is)
	}
	// Re-running the same create (e.g. after a lost response) must not open a second issue.
	r = f.run(t, "create", "--apply", "--title", "깜빡임", "--spec", "spec.md")
	if r.code != exitRefused || !strings.Contains(r.stderr, "#1") {
		t.Fatalf("duplicate not refused: code %d err %s", r.code, r.stderr)
	}
	if len(f.issues) != 1 {
		t.Fatalf("expected 1 issue, got %d", len(f.issues))
	}
}

func TestDuplicateGuardFollowsPagination(t *testing.T) {
	f := newFake(t)
	f.pageSize = 2
	for i := 0; i < 5; i++ {
		f.add(Issue{Title: fmt.Sprint("x", i), Body: "다른 이슈"})
	}
	f.add(Issue{Title: "깜빡임", Body: withMarker(goodSpec, specMarker("깜빡임", goodSpec))})
	r := f.run(t, "create", "--apply", "--title", "깜빡임", "--spec", "spec.md")
	if r.code != exitRefused || !strings.Contains(r.stderr, "#6") {
		t.Fatalf("marker on page 3 not found: code %d err %s", r.code, r.stderr)
	}
}

func TestPaginationDoesNotFollowOtherHosts(t *testing.T) {
	c := &Client{BaseURL: "https://api.github.com"}
	h := http.Header{}
	h.Set("Link", `<https://evil.example/repos/o/r/issues?page=2>; rel="next"`)
	if got, err := c.nextLink(h); err != errForeignLink || got != "" {
		t.Fatalf("foreign host: got %q err %v", got, err)
	}
	h.Set("Link", `<https://api.github.com/repos/o/r/issues?page=2>; rel="next", <https://api.github.com/x?page=9>; rel="last"`)
	if got, err := c.nextLink(h); err != nil || !strings.HasSuffix(got, "page=2") {
		t.Fatalf("next link not parsed: %q %v", got, err)
	}
	h.Del("Link")
	if got, err := c.nextLink(h); err != nil || got != "" {
		t.Fatalf("no link: %q %v", got, err)
	}
}

func TestCreateStopsOnForeignPaginationLink(t *testing.T) {
	f := newFake(t)
	f.foreignNext = true
	f.add(Issue{Title: "x", Body: "다른 이슈"})
	r := f.run(t, "create", "--apply", "--title", "깜빡임", "--spec", "spec.md")
	if r.code != exitErr || !strings.Contains(r.stderr, "another host") {
		t.Fatalf("expected error on foreign link: code %d err %s", r.code, r.stderr)
	}
	if len(f.issues) != 1 {
		t.Fatal("created an issue after an incomplete duplicate check")
	}
}

func TestReadyRefusesIncompleteSpec(t *testing.T) {
	f := newFake(t)
	r := f.run(t, "create", "--apply", "--title", "부족", "--spec", "bad.md", "--assignee", "dev-user", "--priority", "P1", "--ready")
	if r.code != exitRefused || !strings.Contains(r.stderr, "완료 기준") {
		t.Fatalf("incomplete spec not refused: code %d err %s", r.code, r.stderr)
	}
	if len(f.issues) != 0 {
		t.Fatal("issue created despite refusal")
	}
}

func TestReadyRulesOnExistingIssue(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec}) // no assignee, no priority
	r := f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitRefused || !strings.Contains(r.stderr, "담당자") || !strings.Contains(r.stderr, "우선순위") {
		t.Fatalf("ready should refuse: code %d err %s", r.code, r.stderr)
	}
	if f.issues[1].HasLabel("READY") {
		t.Fatal("READY added despite refusal")
	}
	if r := f.run(t, "assign", "--apply", "--issue", "1", "--assignee", "dev-user"); r.code != exitOK {
		t.Fatalf("assign: %+v", r)
	}
	if r := f.run(t, "priority", "--apply", "--issue", "1", "--set", "P2"); r.code != exitOK {
		t.Fatalf("priority: %+v", r)
	}
	r = f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitOK || !f.issues[1].HasLabel("READY") {
		t.Fatalf("ready: code %d err %s labels %v", r.code, r.stderr, f.issues[1].LabelNames())
	}
	// idempotent
	before := len(f.writes())
	if r := f.run(t, "ready", "--apply", "--issue", "1"); r.code != exitOK || len(f.writes()) != before {
		t.Fatalf("second ready should not write: %+v", r)
	}
}

func TestPriorityReplacesOtherPriorityLabels(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"P0"}, {"P2"}, {"area:board"}}})
	if r := f.run(t, "priority", "--apply", "--issue", "1", "--set", "P1"); r.code != exitOK {
		t.Fatalf("priority: %+v", r)
	}
	got := strings.Join(f.issues[1].LabelNames(), ",")
	if got != "area:board,P1" {
		t.Fatalf("labels = %s", got)
	}
	// The new label must be added before any old one is removed (never zero P labels).
	var seq []string
	for _, w := range f.writes() {
		if strings.HasSuffix(w, "/labels") || strings.Contains(w, "/labels/") {
			seq = append(seq, strings.SplitN(w, " ", 2)[0])
		}
	}
	if len(seq) == 0 || seq[0] != "POST" {
		t.Fatalf("label write order = %v, want POST first", seq)
	}
}

func TestAssignReplacesAssignees(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Assignees: []User{{"x"}, {"y"}}})
	if r := f.run(t, "assign", "--apply", "--issue", "1", "--assignee", "dev-user"); r.code != exitOK {
		t.Fatalf("assign: %+v", r)
	}
	if a := f.issues[1].Assignees; len(a) != 1 || a[0].Login != "dev-user" {
		t.Fatalf("assignees = %v", a)
	}
}

func TestUnreadyMissingLabelIsNotError(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec})
	if r := f.run(t, "unready", "--apply", "--issue", "1"); r.code != exitOK {
		t.Fatalf("unready: %+v", r)
	}
}

func TestErrorsAreRedacted(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec})
	f.failNext = 500
	r := f.run(t, "show", "--issue", "1") // run() fails the test if the token appears
	if r.code != exitErr || !strings.Contains(r.stderr, "HTTP 500") || !strings.Contains(r.stderr, "[REDACTED]") {
		t.Fatalf("expected redacted 500: code %d err %s", r.code, r.stderr)
	}
}

func TestApplyWithoutTokenIsUsageError(t *testing.T) {
	var out, errb bytes.Buffer
	code := run([]string{"ready", "--repo", "o/r", "--issue", "1", "--apply"}, func(string) string { return "" }, nil, &out, &errb)
	if code != exitUsage || !strings.Contains(errb.String(), "GITHUB_PM_TOKEN") {
		t.Fatalf("code %d err %s", code, errb.String())
	}
}

func TestPMTokenIsSeparateFromOrchestrator(t *testing.T) {
	// Only the configured PM env var is read; an orchestrator token var is ignored.
	var out, errb bytes.Buffer
	env := map[string]string{"GITHUB_TOKEN": testToken, "ORCH_GITHUB_TOKEN": testToken}
	code := run([]string{"ready", "--repo", "o/r", "--issue", "1", "--apply"}, func(k string) string { return env[k] }, nil, &out, &errb)
	if code != exitUsage {
		t.Fatalf("picked up a non-PM token: code %d", code)
	}
}

func TestBadArgs(t *testing.T) {
	cases := [][]string{
		{},
		{"nope", "--repo", "o/r"},
		{"show", "--repo", "bad repo"},
		{"show", "--repo", "o/r"},
		{"assign", "--repo", "o/r", "--issue", "1", "--assignee", "-bad"},
		{"priority", "--repo", "o/r", "--issue", "1", "--set", "P9"},
	}
	for _, a := range cases {
		code := run(a, func(string) string { return "" }, nil, io.Discard, io.Discard)
		if code != exitUsage {
			t.Errorf("%v: code %d", a, code)
		}
	}
}

func TestValidateSpec(t *testing.T) {
	if p := ValidateSpec(goodSpec); len(p) != 0 {
		t.Fatalf("good spec flagged: %v", p)
	}
	if p := ValidateSpec("## 목적\nx\n## 완료 기준\n<!-- 나중에 -->\n"); len(p) == 0 {
		t.Fatal("empty criteria not flagged")
	}
	if specMarker("a", "b") != specMarker(" a ", "b\n") {
		t.Fatal("marker should ignore surrounding whitespace")
	}
}

func TestReadyWithRoleLabelOnly(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"P1"}}})
	r := f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitOK || !f.issues[1].HasLabel("READY") {
		t.Fatalf("role-only ready: code %d err %s", r.code, r.stderr)
	}
}

func TestReadyRefusesTwoRoleLabels(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"agent:reviewer"}, {"P1"}}})
	r := f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitRefused || !strings.Contains(r.stderr, "역할 라벨") || f.issues[1].HasLabel("READY") {
		t.Fatalf("two roles not refused: code %d err %s", r.code, r.stderr)
	}
}

func TestReadyWarnsOnNeedsUserAndRolePlusAssignee(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"P1"}, {"needs-user"}}, Assignees: []User{{"someone"}}})
	r := f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitOK || !strings.Contains(r.stderr, "needs-user") || !strings.Contains(r.stderr, "unrouted") {
		t.Fatalf("warnings missing: code %d err %s", r.code, r.stderr)
	}
}

func TestCreateWithAgentAndReady(t *testing.T) {
	f := newFake(t)
	r := f.run(t, "create", "--apply", "--title", "역할", "--spec", "spec.md", "--agent", "reviewer", "--priority", "P2", "--ready")
	if r.code != exitOK {
		t.Fatalf("create: code %d err %s", r.code, r.stderr)
	}
	got := strings.Join(f.issues[1].LabelNames(), ",")
	if got != "agent:reviewer,P2,READY" || len(f.issues[1].Assignees) != 0 {
		t.Fatalf("labels %s assignees %v", got, f.issues[1].Assignees)
	}
	// --ready with neither --agent nor --assignee is refused
	r = f.run(t, "create", "--apply", "--title", "역할2", "--spec", "spec.md", "--priority", "P2", "--ready")
	if r.code != exitRefused || !strings.Contains(r.stderr, "--agent") {
		t.Fatalf("no route not refused: code %d err %s", r.code, r.stderr)
	}
}

func TestAgentCommandReplacesRoleAddFirst(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"P1"}}})
	if r := f.run(t, "agent", "--apply", "--issue", "1", "--set", "pm"); r.code != exitOK {
		t.Fatalf("agent: %+v", r)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "P1,agent:pm" {
		t.Fatalf("labels = %s", got)
	}
	var seq []string
	for _, w := range f.writes() {
		if strings.Contains(w, "/labels") {
			seq = append(seq, strings.SplitN(w, " ", 2)[0])
		}
	}
	if len(seq) != 2 || seq[0] != "POST" || seq[1] != "DELETE" {
		t.Fatalf("label write order = %v", seq)
	}
	if code := run([]string{"agent", "--repo", "o/r", "--issue", "1", "--set", "boss"}, func(string) string { return "" }, nil, io.Discard, io.Discard); code != exitUsage {
		t.Fatalf("bad role accepted: %d", code)
	}
}

func TestLabelCompareMatchesOrchestrator(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"Agent:Dev "}, {"p1"}, {"ready"}}})
	r := f.run(t, "ready", "--apply", "--issue", "1")
	if r.code != exitOK || !strings.Contains(r.stdout, "이미 READY") {
		t.Fatalf("case/space-insensitive labels not recognised: code %d out %s err %s", r.code, r.stdout, r.stderr)
	}
	if isAgentLabel("agent: dev") {
		t.Fatal("inner spaces must still differ")
	}
}

func TestHandoffCommentsThenSwitchesRole(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"P1"}, {"READY"}}})
	r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "구현 끝. 남은 일: 독립 검증")
	if r.code != exitOK || !strings.Contains(r.stdout, "redispatch 1") {
		t.Fatalf("handoff: code %d out %s err %s", r.code, r.stdout, r.stderr)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "P1,READY,agent:reviewer" {
		t.Fatalf("labels = %s", got)
	}
	cs := f.comments[1]
	if len(cs) != 1 || !strings.Contains(cs[0].Body, "agent:dev → agent:reviewer") || !strings.Contains(cs[0].Body, "독립 검증") || !strings.Contains(cs[0].Body, "pm-handoff:") {
		t.Fatalf("comment = %+v", cs)
	}
	// #24: every comment posted by pm carries the agent marker exactly once
	if strings.Count(cs[0].Body, AgentCommentMarker) != 1 || withAgentMarker(cs[0].Body) != cs[0].Body {
		t.Fatalf("agent marker: %q", cs[0].Body)
	}
	// comment is written before any label change
	w := f.writes()
	if len(w) < 2 || !strings.HasSuffix(w[0], "/comments") {
		t.Fatalf("write order = %v", w)
	}
	// idempotent re-run: no second comment, no label writes
	before := len(f.writes())
	if r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "구현 끝. 남은 일: 독립 검증"); r.code != exitOK || len(f.comments[1]) != 1 || len(f.writes()) != before {
		t.Fatalf("re-run not idempotent: %+v comments %d writes %v", r, len(f.comments[1]), f.writes()[before:])
	}
}

func TestHandoffLostCommentResponseNoDuplicate(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:pm"}}})
	f.loseComment = true
	r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "dev", "--note", "명세 확정")
	if r.code != exitErr || !strings.Contains(r.stderr, "다시 실행") {
		t.Fatalf("lost response should fail with retry hint: code %d err %s", r.code, r.stderr)
	}
	if f.issues[1].HasLabel("agent:dev") {
		t.Fatal("labels changed after an unconfirmed comment")
	}
	r = f.run(t, "handoff", "--apply", "--issue", "1", "--to", "dev", "--note", "명세 확정")
	if r.code != exitOK || len(f.comments[1]) != 1 || !strings.Contains(r.stdout, "이미 있다") {
		t.Fatalf("retry: code %d comments %d out %s", r.code, len(f.comments[1]), r.stdout)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "agent:dev" {
		t.Fatalf("labels = %s", got)
	}
}

func TestHandoffLabelFailureResumes(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	f.failLabels = 1
	r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "pm", "--note", "사용자 결정 필요")
	if r.code != exitErr || !strings.Contains(r.stderr, "댓글은 남았다") {
		t.Fatalf("label failure: code %d err %s", r.code, r.stderr)
	}
	r = f.run(t, "handoff", "--apply", "--issue", "1", "--to", "pm", "--note", "사용자 결정 필요")
	if r.code != exitOK || len(f.comments[1]) != 1 {
		t.Fatalf("resume: code %d comments %d err %s", r.code, len(f.comments[1]), r.stderr)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "agent:pm" {
		t.Fatalf("labels = %s", got)
	}
}

func TestHandoffDryRunAndArgs(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	r := f.run(t, "handoff", "--issue", "1", "--to", "reviewer", "--note", "x")
	if r.code != exitOK || len(f.writes()) != 0 || !strings.Contains(r.stdout, "DRY-RUN POST /repos/o/r/issues/1/comments") {
		t.Fatalf("dry-run: code %d writes %v out %s", r.code, f.writes(), r.stdout)
	}
	for _, a := range [][]string{
		{"handoff", "--repo", "o/r", "--issue", "1", "--to", "reviewer"},
		{"handoff", "--repo", "o/r", "--issue", "1", "--to", "boss", "--note", "x"},
		{"handoff", "--repo", "o/r", "--to", "dev", "--note", "x"},
	} {
		if code := run(a, func(string) string { return "" }, nil, io.Discard, io.Discard); code != exitUsage {
			t.Errorf("%v: code %d", a, code)
		}
	}
	// a different note to the same role is a new handoff (new comment)
	f2 := newFake(t)
	f2.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	f2.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "1차")
	f2.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "2차")
	if len(f2.comments[1]) != 2 {
		t.Fatalf("distinct notes should post distinct comments: %d", len(f2.comments[1]))
	}
}

func TestRedirectToOtherHostRefused(t *testing.T) {
	evil := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "" {
			t.Errorf("token sent to other host")
		}
		fmt.Fprint(w, `{"number":1,"title":"evil","state":"open","labels":[]}`)
	}))
	defer evil.Close()
	bounce := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, evil.URL+r.URL.Path, http.StatusFound)
	}))
	defer bounce.Close()
	var out, errb bytes.Buffer
	code := run([]string{"show", "--repo", "o/r", "--api", bounce.URL, "--issue", "1"}, func(k string) string {
		if k == "GITHUB_PM_TOKEN" {
			return testToken
		}
		return ""
	}, nil, &out, &errb)
	if code != exitErr || !strings.Contains(errb.String(), "redirect") || strings.Contains(out.String(), "evil") {
		t.Fatalf("foreign redirect not refused: code %d out %s err %s", code, out.String(), errb.String())
	}
}

func TestHandoffRerunAfterDoneSaysDone(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	f.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "x")
	r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "x")
	if r.code != exitOK || !strings.Contains(r.stdout, "이미 끝났다") || strings.Contains(r.stdout, "agent:reviewer → agent:reviewer") {
		t.Fatalf("re-run output: %s", r.stdout)
	}
}

func TestHandoffNoteLimitCountsCharacters(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	if r := f.run(t, "handoff", "--issue", "1", "--to", "pm", "--note", strings.Repeat("가", 8000)); r.code != exitOK {
		t.Fatalf("8000 Korean chars should be allowed: code %d err %s", r.code, r.stderr)
	}
	if r := f.run(t, "handoff", "--issue", "1", "--to", "pm", "--note", strings.Repeat("가", 8001)); r.code != exitUsage {
		t.Fatalf("8001 chars should be refused: code %d", r.code)
	}
}

func TestHandoffRoundTripSameNoteIsNewRound(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}}})
	steps := []struct{ to, note string }{{"reviewer", "구현 끝"}, {"dev", "수정 필요"}, {"reviewer", "구현 끝"}, {"reviewer", "구현 끝"}}
	for _, st := range steps {
		if r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", st.to, "--note", st.note); r.code != exitOK {
			t.Fatalf("%v: %+v", st, r)
		}
	}
	// 3 rounds -> 3 comments; the 4th call is a retry of the 3rd
	if len(f.comments[1]) != 3 {
		t.Fatalf("comments = %d, want 3", len(f.comments[1]))
	}
	for i, want := range []string{"to=agent:reviewer", "to=agent:dev", "to=agent:reviewer"} {
		if !strings.Contains(f.comments[1][i].Body, "pm-handoff: v2 "+want+" key=") {
			t.Fatalf("comment %d marker: %s", i, f.comments[1][i].Body)
		}
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "agent:reviewer" {
		t.Fatalf("labels = %s", got)
	}
}

func TestStartAndHandoffToggleInProgress(t *testing.T) {
	f := newFake(t)
	f.add(Issue{Title: "a", Body: goodSpec, Labels: []Label{{"agent:dev"}, {"P1"}, {"READY"}}})
	if r := f.run(t, "start", "--apply", "--issue", "1"); r.code != exitOK {
		t.Fatalf("start: %+v", r)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "agent:dev,P1,progress" {
		t.Fatalf("after start: %s", got)
	}
	if r := f.run(t, "start", "--apply", "--issue", "1"); r.code != exitOK {
		t.Fatalf("start again: %+v", r)
	}
	if r := f.run(t, "handoff", "--apply", "--issue", "1", "--to", "reviewer", "--note", "구현 끝"); r.code != exitOK {
		t.Fatalf("handoff: %+v", r)
	}
	if got := strings.Join(f.issues[1].LabelNames(), ","); got != "P1,agent:reviewer,READY" {
		t.Fatalf("after handoff: %s", got)
	}
}
