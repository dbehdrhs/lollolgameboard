package rigq

import (
	"context"
	"strings"
	"testing"
)

type scripted struct {
	out, errb string
	code      int
	err       error
	args      []string
	stdin     string
}

func (s *scripted) Run(ctx context.Context, args []string, stdin []byte) ([]byte, []byte, int, error) {
	s.args, s.stdin = args, string(stdin)
	return []byte(s.out), []byte(s.errb), s.code, s.err
}

func TestCreateArgsAndOK(t *testing.T) {
	r := &scripted{out: `{"qitemId":"qitem-gh-a-b-1","state":"pending","destinationSession":"dev@x","closureReason":null}`}
	res := Client{Runner: r}.Create(context.Background(), CreateRequest{QitemID: "qitem-gh-a-b-1", Source: "src", Destination: "dev@x",
		Priority: "urgent", Summary: "s", Body: "multi\nline `body`", Tags: []string{"t1", "t2"}, Mission: "m"})
	if res.Outcome != OK || res.Row.State != "pending" {
		t.Fatalf("%+v", res)
	}
	j := strings.Join(r.args, " ")
	for _, want := range []string{"queue create", "--id qitem-gh-a-b-1", "--source src", "--destination dev@x", "--priority urgent", "--body-file -", "--tags t1,t2", "--mission m", "--full --json"} {
		if !strings.Contains(j, want) {
			t.Errorf("args missing %q: %s", want, j)
		}
	}
	if r.stdin != "multi\nline `body`" {
		t.Errorf("body not via stdin: %q", r.stdin)
	}
}

func TestClassify(t *testing.T) {
	cases := []struct {
		s         scripted
		want      Outcome
		permanent bool
	}{
		{scripted{out: `{"error":"qitem_not_found","hint":"x"}`, code: 1}, NotFound, false},
		{scripted{out: `{"error":"qitem_id_reuse"}`, code: 1}, Refused, true},
		{scripted{out: `{"error":"invalid_human_questions"}`, code: 1}, Refused, true},
		{scripted{out: `{"error":"daemon_busy"}`, code: 1}, Refused, false},
		{scripted{out: `{"error":"remote_queue_write_failed","outcome":"indeterminate"}`, code: 2}, Unknown, false},
		{scripted{out: ``, errb: "connect ECONNREFUSED", code: 1}, Unknown, false},
		{scripted{err: context.DeadlineExceeded, code: -1}, Unknown, false},
		{scripted{out: `{"state":"pending"}`, code: 0}, Unknown, false},
	}
	for i, c := range cases {
		s := c.s
		res := Client{Runner: &s}.Show(context.Background(), "x")
		if res.Outcome != c.want || res.Permanent() != c.permanent {
			t.Errorf("case %d: %+v permanent=%v", i, res, res.Permanent())
		}
	}
}

func TestFilterEnvDropsTokenKeepsSeat(t *testing.T) {
	env := []string{"PATH=/bin", "ORCH_GH_TOKEN=ghp_x", "GH_TOKEN=y", "OPENRIG_SESSION_NAME=dev@x", "ORCH_GH_TOKEN_OTHER=keep"}
	out := FilterEnv(env, []string{"ORCH_GH_TOKEN", "GH_TOKEN"})
	j := strings.Join(out, " ")
	if strings.Contains(j, "ghp_x") || strings.Contains(j, "GH_TOKEN=y") || !strings.Contains(j, "OPENRIG_SESSION_NAME=dev@x") || !strings.Contains(j, "ORCH_GH_TOKEN_OTHER=keep") {
		t.Fatal(j)
	}
}

func TestTerminalClosedFinished(t *testing.T) {
	type w struct{ term, closed bool }
	for s, want := range map[string]w{
		"done": {true, false}, "handed-off": {true, false},
		"canceled": {false, true}, "denied": {false, true}, "failed": {false, true},
		"pending": {}, "in-progress": {}, "blocked": {}, "parked": {}, "working": {}, "needs-input": {}, "missing": {},
	} {
		if Terminal(s) != want.term || Closed(s) != want.closed || Finished(s) != (want.term || want.closed) {
			t.Error(s)
		}
	}
}
