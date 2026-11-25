// Command pm is the PM's GitHub issue tool for the agent-orchestrator flow:
// write a spec → create the issue → set one assignee and one priority → mark READY.
//
// It needs no gh install. It is separate from the orchestrator on purpose:
//   - the orchestrator only reads issues (its own read token, config token_env)
//   - this tool writes issues with the PM's write token (env GITHUB_PM_TOKEN by default)
//
// Writes are dry-run unless --apply is given. See ../../docs/pm-workflow.md.
package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"regexp"
	"strings"
	"time"
	"unicode/utf8"
)

const (
	exitOK       = 0
	exitErr      = 1
	exitUsage    = 2
	exitRefused  = 3 // validation failed or a duplicate was found
	defaultAPI   = "https://api.github.com"
	defaultToken = "GITHUB_PM_TOKEN"
	maxListPages = 20
)

var repoRe = regexp.MustCompile(`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`)
var loginRe = regexp.MustCompile(`^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$`)

func main() {
	os.Exit(run(os.Args[1:], os.Getenv, os.ReadFile, os.Stdout, os.Stderr))
}

const usage = `사용법: pm <명령> [옵션]

명령:
  create   --title T --spec FILE [--agent dev|reviewer|pm] [--assignee LOGIN] [--priority P0|P1|P2] [--ready]
  agent    --issue N --set dev|reviewer|pm   역할 라벨을 이것 하나로 바꾼다(agent:*)
  handoff  --issue N --to dev|reviewer|pm (--note TEXT | --note-file F)
                                            인계: 같은 이슈에 '이전 역할 → 새 역할, 사유/남은 일' 댓글을 달고 역할 라벨을 바꾼다
  assign   --issue N --assignee LOGIN        담당자를 이 한 명으로 바꾼다
  priority --issue N --set P0|P1|P2          다른 P 라벨을 떼고 이것만 붙인다
  ready    --issue N                         READY 규칙(명세·P 1개·역할 1개 또는 담당 1명)을 확인하고 붙인다
  unready  --issue N                         READY를 뗀다
  start    --issue N                         착수: READY → progress(담당 좌석이 큐 row를 claim했을 때)
  show     --issue N                         상태와 READY 규칙 점검 결과

공통 옵션:
  --repo OWNER/REPO   (또는 환경변수 PM_REPO)
  --api URL           기본 https://api.github.com
  --token-env NAME    쓰기 토큰 환경변수 이름(기본 GITHUB_PM_TOKEN). 배정 프로그램 토큰과 따로 둔다.
  --timeout 20s
  --apply             실제로 쓴다. 없으면 쓰기 요청을 출력만 한다(DRY-RUN).
`

type common struct {
	repo, api, tokenEnv string
	timeout             time.Duration
	apply               bool
	issue               int
}

func run(args []string, getenv func(string) string, readFile func(string) ([]byte, error), stdout, stderr io.Writer) int {
	if len(args) == 0 || args[0] == "-h" || args[0] == "--help" || args[0] == "help" {
		fmt.Fprint(stderr, usage)
		return exitUsage
	}
	cmd := args[0]
	fs := flag.NewFlagSet("pm "+cmd, flag.ContinueOnError)
	fs.SetOutput(stderr)
	var c common
	fs.StringVar(&c.repo, "repo", getenv("PM_REPO"), "OWNER/REPO")
	fs.StringVar(&c.api, "api", defaultAPI, "GitHub API base URL")
	fs.StringVar(&c.tokenEnv, "token-env", defaultToken, "env var holding the PM write token")
	fs.DurationVar(&c.timeout, "timeout", 20*time.Second, "per-request timeout")
	fs.BoolVar(&c.apply, "apply", false, "perform writes (default: dry-run)")
	fs.IntVar(&c.issue, "issue", 0, "issue number")
	title := fs.String("title", "", "issue title (create)")
	specFile := fs.String("spec", "", "markdown spec file (create)")
	assignee := fs.String("assignee", "", "GitHub login")
	prio := fs.String("priority", "", "P0|P1|P2 (create)")
	set := fs.String("set", "", "P0|P1|P2 (priority)")
	ready := fs.Bool("ready", false, "mark READY after create (create)")
	agent := fs.String("agent", "", "dev|reviewer|pm role label (create)")
	to := fs.String("to", "", "dev|reviewer|pm (handoff)")
	note := fs.String("note", "", "handoff reason / remaining work (handoff)")
	noteFile := fs.String("note-file", "", "file with the handoff note (handoff)")
	allowDup := fs.Bool("allow-duplicate", false, "create even if the same spec already exists")
	if err := fs.Parse(args[1:]); err != nil {
		return exitUsage
	}
	if !repoRe.MatchString(c.repo) {
		fmt.Fprintln(stderr, "--repo OWNER/REPO가 필요하다")
		return exitUsage
	}
	if *agent != "" && agentRoles[*agent] == "" {
		fmt.Fprintln(stderr, "--agent는 dev|reviewer|pm 중 하나다")
		return exitUsage
	}
	if *assignee != "" && !loginRe.MatchString(*assignee) {
		fmt.Fprintln(stderr, "--assignee가 GitHub 로그인 형식이 아니다")
		return exitUsage
	}
	token := getenv(c.tokenEnv)
	if c.apply && token == "" {
		fmt.Fprintf(stderr, "--apply에는 환경변수 %s의 쓰기 토큰이 필요하다(값은 출력하지 않는다)\n", c.tokenEnv)
		return exitUsage
	}
	cl := &Client{
		BaseURL: strings.TrimRight(c.api, "/"),
		Repo:    c.repo,
		Token:   token,
		HTTP:    &http.Client{Timeout: c.timeout, CheckRedirect: sameHostRedirect(c.api)},
		DryRun:  !c.apply,
		Out:     stdout,
	}
	ctx := context.Background()
	needIssue := func() bool {
		if c.issue <= 0 {
			fmt.Fprintln(stderr, "--issue N이 필요하다")
			return false
		}
		return true
	}

	var err error
	code := exitOK
	switch cmd {
	case "create":
		code, err = cmdCreate(ctx, cl, readFile, *title, *specFile, *agent, *assignee, *prio, *ready, *allowDup, stdout, stderr)
	case "assign":
		if !needIssue() || *assignee == "" {
			fmt.Fprintln(stderr, "assign에는 --issue와 --assignee가 필요하다")
			return exitUsage
		}
		err = cl.SetAssignees(ctx, c.issue, []string{*assignee})
		if err == nil && c.apply {
			fmt.Fprintf(stdout, "#%d 담당자 = %s\n", c.issue, *assignee)
		}
	case "agent":
		if !needIssue() || agentRoles[*set] == "" {
			fmt.Fprintln(stderr, "agent에는 --issue와 --set dev|reviewer|pm이 필요하다")
			return exitUsage
		}
		err = setAgent(ctx, cl, c.issue, agentRoles[*set])
		if err == nil && c.apply {
			fmt.Fprintf(stdout, "#%d 역할 = %s\n", c.issue, agentRoles[*set])
		}
	case "handoff":
		if !needIssue() || agentRoles[*to] == "" {
			fmt.Fprintln(stderr, "handoff에는 --issue와 --to dev|reviewer|pm이 필요하다")
			return exitUsage
		}
		text := *note
		if *noteFile != "" {
			b, rerr := readFile(*noteFile)
			if rerr != nil {
				fmt.Fprintln(stderr, "--note-file을 읽지 못했다:", rerr)
				return exitUsage
			}
			text = string(b)
		}
		if strings.TrimSpace(text) == "" || utf8.RuneCountInString(text) > 8000 {
			fmt.Fprintln(stderr, "handoff에는 인계 사유/남은 일(--note 또는 --note-file, 8000자 이하)이 필요하다")
			return exitUsage
		}
		code, err = cmdHandoff(ctx, cl, c.issue, agentRoles[*to], text, stdout, stderr)
	case "priority":
		if !needIssue() || !isPriority(*set) {
			fmt.Fprintln(stderr, "priority에는 --issue와 --set P0|P1|P2가 필요하다")
			return exitUsage
		}
		err = setPriority(ctx, cl, c.issue, *set)
		if err == nil && c.apply {
			fmt.Fprintf(stdout, "#%d 우선순위 = %s\n", c.issue, *set)
		}
	case "ready":
		if !needIssue() {
			return exitUsage
		}
		code, err = cmdReady(ctx, cl, c.issue, stdout, stderr)
	case "start":
		if !needIssue() {
			return exitUsage
		}
		err = swapLabel(ctx, cl, c.issue, readyLabel, inProgressLabel)
		if err == nil && c.apply {
			fmt.Fprintf(stdout, "#%d 착수: %s → %s\n", c.issue, readyLabel, inProgressLabel)
		}
	case "unready":
		if !needIssue() {
			return exitUsage
		}
		err = cl.RemoveLabel(ctx, c.issue, readyLabel)
		if err == nil && c.apply {
			fmt.Fprintf(stdout, "#%d READY 해제\n", c.issue)
		}
	case "show":
		if !needIssue() {
			return exitUsage
		}
		err = cmdShow(ctx, cl, c.issue, stdout)
	default:
		fmt.Fprintf(stderr, "모르는 명령: %s\n\n%s", cmd, usage)
		return exitUsage
	}
	if err != nil {
		fmt.Fprintln(stderr, "오류:", cl.redact(err.Error()))
		return exitErr
	}
	return code
}

// setPriority adds the new P label first and only then removes the others, so the
// issue is never briefly without a priority (the orchestrator would read that as
// routine and could dispatch it at the wrong priority).
// sameHostRedirect refuses redirects that leave the API host, so neither the token
// nor a foreign response body is ever used.
func sameHostRedirect(api string) func(*http.Request, []*http.Request) error {
	base, _ := url.Parse(api)
	return func(req *http.Request, via []*http.Request) error {
		if base == nil || req.URL.Scheme != base.Scheme || req.URL.Host != base.Host {
			return fmt.Errorf("redirect to another host refused: %s", req.URL.Host)
		}
		if len(via) >= 5 {
			return fmt.Errorf("too many redirects")
		}
		return nil
	}
}

// swapLabel replaces from with to: add to first, then remove from, so the issue never
// briefly has neither. Idempotent when already swapped.
func swapLabel(ctx context.Context, cl *Client, n int, from, to string) error {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return err
	}
	if !is.HasLabel(to) {
		if err := cl.AddLabels(ctx, n, []string{to}); err != nil {
			return err
		}
	}
	for _, l := range is.Labels {
		if sameLabel(l.Name, from) {
			if err := cl.RemoveLabel(ctx, n, l.Name); err != nil {
				return err
			}
		}
	}
	return nil
}

func setPriority(ctx context.Context, cl *Client, n int, p string) error {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return err
	}
	if !is.HasLabel(p) {
		if err := cl.AddLabels(ctx, n, []string{p}); err != nil {
			return err
		}
	}
	for _, l := range is.Labels {
		if isPriority(l.Name) && !sameLabel(l.Name, p) {
			if err := cl.RemoveLabel(ctx, n, l.Name); err != nil {
				return err
			}
		}
	}
	return nil
}

// setAgent, like setPriority, adds the new role label before removing others so the
// issue is never briefly without a route.
func setAgent(ctx context.Context, cl *Client, n int, label string) error {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return err
	}
	if !is.HasLabel(label) {
		if err := cl.AddLabels(ctx, n, []string{label}); err != nil {
			return err
		}
	}
	for _, l := range is.Labels {
		if isAgentLabel(l.Name) && !sameLabel(l.Name, label) {
			if err := cl.RemoveLabel(ctx, n, l.Name); err != nil {
				return err
			}
		}
	}
	return nil
}

// cmdHandoff hands an issue to another role on GitHub:
//  1. post one handoff comment (previous role → new role, reason/remaining work),
//     skipped only if the latest handoff comment has the same key (a retry);
//  2. switch the role label (add new first, then remove the others).
//
// The comment goes first so the intent is recorded even if the label step fails.
// Re-running after any partial failure or lost response converges without a duplicate
// comment. Dispatching to the new seat is not done here: the orchestrator does not
// re-dispatch an already dispatched issue, so the operator runs
// `orchestrator redispatch N` once the previous queue row is terminal.
func cmdHandoff(ctx context.Context, cl *Client, n int, toLabel, note string, stdout, stderr io.Writer) (int, error) {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return exitErr, err
	}
	if len(is.PullRequest) > 0 {
		fmt.Fprintln(stderr, "PR은 인계 대상이 아니다")
		return exitRefused, nil
	}
	var from []string
	for _, l := range is.Labels {
		if isAgentLabel(l.Name) {
			from = append(from, strings.TrimSpace(l.Name))
		}
	}
	fromText := strings.Join(from, ", ")
	if fromText == "" {
		fromText = "(역할 없음)"
	}
	key := handoffKey(cl.Repo, n, toLabel, note)
	marker := handoffMarker(toLabel, key)
	posted := false
	if cl.Token != "" || !cl.DryRun {
		comments, err := cl.ListComments(ctx, n, maxListPages)
		if err != nil {
			return exitErr, fmt.Errorf("인계 댓글 중복 확인 실패(아무것도 바꾸지 않았다): %w", err)
		}
		// Only the latest handoff comment decides whether this is a retry.
		last := ""
		for _, cm := range comments {
			if strings.Contains(cm.Body, handoffPrefix) {
				last = cm.Body
			}
		}
		posted = last != "" && strings.Contains(last, "key="+key)
	}
	if posted {
		fmt.Fprintf(stdout, "#%d 인계 댓글은 이미 있다(다시 달지 않는다)\n", n)
	} else {
		body := fmt.Sprintf("**인계** %s → %s\n\n**사유 / 남은 일**\n%s\n\n다음: 이전 큐 row가 끝난 뒤(terminal) `orchestrator redispatch %d`로 새 좌석에 배정한다.\n\n<!-- %s -->\n",
			fromText, toLabel, strings.TrimSpace(note), n, marker)
		if err := cl.CreateComment(ctx, n, body); err != nil {
			return exitErr, fmt.Errorf("%w (결과 불명일 수 있다: 같은 명령을 다시 실행하면 댓글 중복 없이 이어서 한다)", err)
		}
	}
	if err := setAgent(ctx, cl, n, toLabel); err != nil {
		return exitErr, fmt.Errorf("역할 라벨 교체 실패(댓글은 남았다; 같은 명령을 다시 실행하면 이어서 한다): %w", err)
	}
	// The next seat has not started yet: progress goes back to READY (team rule, #19).
	if is.HasLabel(inProgressLabel) {
		if err := swapLabel(ctx, cl, n, inProgressLabel, readyLabel); err != nil {
			return exitErr, fmt.Errorf("progress → READY 되돌리기 실패(같은 명령을 다시 실행하면 이어서 한다): %w", err)
		}
	}
	if !cl.DryRun && posted && fromText == toLabel {
		fmt.Fprintf(stdout, "#%d 인계는 이미 끝났다(현재 역할 %s)\n다음: 이전 큐 row가 terminal인지 확인한 뒤 orchestrator redispatch %d\n", n, toLabel, n)
		return exitOK, nil
	}
	if !cl.DryRun {
		fmt.Fprintf(stdout, "#%d 인계: %s → %s\n다음: 이전 큐 row가 terminal인지 확인한 뒤 orchestrator redispatch %d\n", n, fromText, toLabel, n)
	}
	return exitOK, nil
}

func cmdCreate(ctx context.Context, cl *Client, readFile func(string) ([]byte, error), title, specFile, agent, assignee, prio string, ready, allowDup bool, stdout, stderr io.Writer) (int, error) {
	if strings.TrimSpace(title) == "" || specFile == "" {
		fmt.Fprintln(stderr, "create에는 --title과 --spec이 필요하다")
		return exitUsage, nil
	}
	if prio != "" && !isPriority(prio) {
		fmt.Fprintln(stderr, "--priority는 P0|P1|P2 중 하나다")
		return exitUsage, nil
	}
	raw, err := readFile(specFile)
	if err != nil {
		return exitErr, fmt.Errorf("명세 파일을 읽지 못했다: %w", err)
	}
	body := string(raw)
	probs := ValidateSpec(body)
	if ready {
		if agent == "" && assignee == "" {
			probs = append(probs, "--ready에는 --agent 또는 --assignee가 필요하다")
		}
		if prio == "" {
			probs = append(probs, "--ready에는 --priority가 필요하다")
		}
	}
	if len(probs) > 0 && ready {
		printProblems(stderr, probs)
		return exitRefused, nil
	}
	if len(probs) > 0 {
		fmt.Fprintln(stderr, "참고: 이대로는 READY가 될 수 없다(만들기는 한다):")
		printProblems(stderr, probs)
	}
	marker := specMarker(title, body)
	// Duplicate guard: a create retried after a lost response must not open a second issue.
	// Only possible to check when we can read the repository.
	if cl.Token != "" || !cl.DryRun {
		all, err := cl.ListAllIssues(ctx, maxListPages)
		if err != nil {
			return exitErr, fmt.Errorf("중복 확인 실패(만들지 않았다): %w", err)
		}
		for _, is := range all {
			if strings.Contains(is.Body, marker) && !allowDup {
				fmt.Fprintf(stderr, "같은 명세의 이슈가 이미 있다: #%d %s (다시 만들려면 --allow-duplicate)\n", is.Number, is.HTMLURL)
				return exitRefused, nil
			}
		}
	} else {
		fmt.Fprintln(stderr, "참고: 토큰이 없어 중복 확인은 건너뛴다(DRY-RUN)")
	}
	req := createReq{Title: strings.TrimSpace(title), Body: withMarker(body, marker)}
	if assignee != "" {
		req.Assignees = []string{assignee}
	}
	if agent != "" {
		req.Labels = append(req.Labels, agentRoles[agent])
	}
	if prio != "" {
		req.Labels = append(req.Labels, prio)
	}
	if ready {
		req.Labels = append(req.Labels, readyLabel)
	}
	// Not retried: an unknown outcome is resolved by re-running, which hits the marker check.
	is, err := cl.CreateIssue(ctx, req)
	if err != nil {
		return exitErr, fmt.Errorf("%w (결과 불명일 수 있다: 같은 명령을 다시 실행하면 중복 확인부터 한다)", err)
	}
	if !cl.DryRun {
		fmt.Fprintf(stdout, "만듦: #%d %s\n", is.Number, is.HTMLURL)
	}
	return exitOK, nil
}

func cmdReady(ctx context.Context, cl *Client, n int, stdout, stderr io.Writer) (int, error) {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return exitErr, err
	}
	if len(is.PullRequest) > 0 {
		fmt.Fprintln(stderr, "PR에는 READY를 붙이지 않는다")
		return exitRefused, nil
	}
	if probs := ReadyProblems(is); len(probs) > 0 {
		fmt.Fprintf(stderr, "#%d는 READY 규칙을 만족하지 않는다:\n", n)
		printProblems(stderr, probs)
		return exitRefused, nil
	}
	if w := ReadyWarnings(is); len(w) > 0 {
		fmt.Fprintln(stderr, "참고:")
		printProblems(stderr, w)
	}
	if is.HasLabel(readyLabel) {
		fmt.Fprintf(stdout, "#%d는 이미 READY다\n", n)
		return exitOK, nil
	}
	if err := cl.AddLabels(ctx, n, []string{readyLabel}); err != nil {
		return exitErr, err
	}
	if !cl.DryRun {
		fmt.Fprintf(stdout, "#%d READY\n", n)
	}
	return exitOK, nil
}

func cmdShow(ctx context.Context, cl *Client, n int, stdout io.Writer) error {
	is, err := cl.GetIssue(ctx, n)
	if err != nil {
		return err
	}
	var who []string
	for _, a := range is.Assignees {
		who = append(who, a.Login)
	}
	fmt.Fprintf(stdout, "#%d %s\n상태: %s\n담당: %s\n라벨: %s\n", is.Number, is.Title, is.State, strings.Join(who, ", "), strings.Join(is.LabelNames(), ", "))
	if probs := ReadyProblems(is); len(probs) > 0 {
		fmt.Fprintln(stdout, "READY 점검: 안 됨")
		printProblems(stdout, probs)
	} else {
		fmt.Fprintln(stdout, "READY 점검: 됨")
	}
	if w := ReadyWarnings(is); len(w) > 0 {
		fmt.Fprintln(stdout, "참고:")
		printProblems(stdout, w)
	}
	return nil
}

func printProblems(w io.Writer, probs []string) {
	for _, p := range probs {
		fmt.Fprintln(w, "  - "+p)
	}
}
