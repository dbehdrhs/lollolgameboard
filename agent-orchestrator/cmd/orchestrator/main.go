// Command orchestrator assigns READY GitHub issues to OpenRig seats.
//
//	orchestrator [-config path] run [--once | --interval 5m] [--dry-run]
//	orchestrator [-config path] status [--issue N] [--json]
//	orchestrator [-config path] retry <issue>
//	orchestrator [-config path] redispatch <issue>
//	orchestrator [-config path] logs [--issue N] [--since 1h] [--level error]
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"text/tabwriter"
	"time"
	"unicode/utf8"

	"lollolfc.local/agent-orchestrator/internal/config"
	"lollolfc.local/agent-orchestrator/internal/core"
	"lollolfc.local/agent-orchestrator/internal/ghclient"
	"lollolfc.local/agent-orchestrator/internal/lock"
	"lollolfc.local/agent-orchestrator/internal/logx"
	"lollolfc.local/agent-orchestrator/internal/rigq"
	"lollolfc.local/agent-orchestrator/internal/store"
)

const usage = `usage: orchestrator [-config config.json] <command> [flags]

commands:
  run [--once] [--interval 5m] [--dry-run]   one cycle by default; --interval loops
  status [--issue N] [--json]                per-issue state table
  retry <issue>                              failed → resend with the SAME id
  redispatch <issue>                         new row with -r{n} id
  logs [--issue N] [--since 1h] [--level info|warn|error]
`

func main() { os.Exit(run(os.Args[1:], os.Stdout, os.Stderr)) }

func run(args []string, stdout, stderr io.Writer) int {
	global := flag.NewFlagSet("orchestrator", flag.ContinueOnError)
	global.SetOutput(stderr)
	cfgPath := global.String("config", "config.json", "config file")
	global.Usage = func() { fmt.Fprint(stderr, usage) }
	if err := global.Parse(args); err != nil {
		return 2
	}
	rest := global.Args()
	if len(rest) == 0 {
		fmt.Fprint(stderr, usage)
		return 2
	}
	cfg, err := config.Load(*cfgPath)
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}
	token := ""
	if cfg.TokenEnv != "" {
		token = os.Getenv(cfg.TokenEnv)
	}
	wtoken := ""
	if cfg.WriteTokenEnv != "" {
		wtoken = os.Getenv(cfg.WriteTokenEnv)
	}
	red := logx.NewRedactor(token, wtoken)
	lg, err := logx.New(cfg.LogDir, red)
	if err != nil {
		fmt.Fprintln(stderr, "error: log dir:", err)
		return 1
	}
	lg.Echo = stderr
	seat := ""
	for _, v := range rigq.SeatEnvVars {
		if s := os.Getenv(v); s != "" {
			seat = s
			break
		}
	}
	drop := []string{"GITHUB_TOKEN", "GH_TOKEN"}
	if cfg.TokenEnv != "" {
		drop = append(drop, cfg.TokenEnv)
	}
	if cfg.WriteTokenEnv != "" {
		drop = append(drop, cfg.WriteTokenEnv)
	}
	gh := &ghclient.Client{BaseURL: cfg.GitHubAPI, Token: token, MaxPages: cfg.MaxPages,
		HTTP: &http.Client{Timeout: cfg.GitHubTimeout.Duration}}
	o := &core.Orchestrator{
		Cfg:          cfg,
		GH:           gh,
		Comments:     gh,
		Events:       gh,
		Issues:       gh,
		Closed:       gh, // #35 closure notice
		Rig:          rigq.Client{Runner: rigq.ExecRunner{Bin: cfg.RigBin, DropEnv: drop}},
		Store:        store.Store{Dir: cfg.StateDir},
		Log:          lg,
		SeatIdentity: seat,
	}
	if wtoken != "" {
		o.Labels = &ghclient.Client{BaseURL: cfg.GitHubAPI, Token: wtoken, MaxPages: cfg.MaxPages,
			HTTP: &http.Client{Timeout: cfg.GitHubTimeout.Duration}}
	}
	cmd, cargs := rest[0], rest[1:]
	switch cmd {
	case "run":
		return cmdRun(o, cargs, stdout, stderr)
	case "status":
		return cmdStatus(o, cargs, stdout, stderr)
	case "retry", "redispatch":
		if len(cargs) != 1 {
			fmt.Fprintf(stderr, "usage: orchestrator %s <issue>\n", cmd)
			return 2
		}
		fn := o.Retry
		if cmd == "redispatch" {
			fn = o.Redispatch
		}
		msg, err := fn(cargs[0])
		if errors.Is(err, lock.ErrBusy) {
			fmt.Fprintln(stderr, "error: 다른 orchestrator가 실행 중이다(잠금). 끝난 뒤 다시 실행한다.")
			return 3
		}
		if err != nil {
			fmt.Fprintln(stderr, "error:", err)
			return 1
		}
		fmt.Fprintln(stdout, msg)
		return 0
	case "logs":
		return cmdLogs(cfg, cargs, stdout, stderr)
	}
	fmt.Fprint(stderr, usage)
	return 2
}

func cmdRun(o *core.Orchestrator, args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("run", flag.ContinueOnError)
	fs.SetOutput(stderr)
	once := fs.Bool("once", false, "run one cycle (default)")
	interval := fs.Duration("interval", 0, "loop with this interval (off unless given)")
	dry := fs.Bool("dry-run", false, "list and route only; no queue calls, no state writes")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	if *once && *interval > 0 {
		fmt.Fprintln(stderr, "error: --once and --interval are exclusive")
		return 2
	}
	if *interval < 0 || (*interval > 0 && *interval < 30*time.Second) {
		fmt.Fprintln(stderr, "error: --interval must be >= 30s")
		return 2
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	cycle := func() int {
		rep, err := o.RunOnce(core.WithCycleStart(ctx, time.Now().UTC()), *dry)
		printReport(stdout, rep, *dry)
		if err != nil {
			fmt.Fprintln(stderr, "error:", err)
			if errors.Is(err, store.ErrCorrupt) || errors.Is(err, core.ErrSeatIdentity) {
				return 4
			}
			return 1
		}
		if rep.Skipped {
			return 3
		}
		return 0
	}
	if *interval == 0 {
		return cycle()
	}
	o.Log.Log(logx.Info, "loop_start", "", "", map[string]string{"interval": interval.String()})
	for {
		if code := cycle(); code == 4 {
			return code // corrupt state / identity: stop, do not loop on it
		}
		t := time.NewTimer(*interval)
		select {
		case <-ctx.Done():
			t.Stop()
			o.Log.Log(logx.Info, "loop_stop", "", "", nil)
			return 0
		case <-t.C:
		}
	}
}

func printReport(w io.Writer, rep core.Report, dry bool) {
	if rep.Skipped {
		fmt.Fprintln(w, "skipped: lock held by another orchestrator")
		return
	}
	if dry {
		tw := tabwriter.NewWriter(w, 0, 2, 2, ' ', 0)
		fmt.Fprintln(tw, "ISSUE\tCURRENT\tDECISION\tSEAT\tPRIORITY\tQITEM")
		for _, p := range rep.Plans {
			dec := "dispatch"
			switch {
			case p.Current == store.Dispatched || p.Current == store.Failed:
				dec = "keep (" + p.Current + ")" // never re-dispatched on re-label
			case p.Held:
				dec = "held:" + p.Reason
			case p.Reason != "":
				dec = "unrouted: " + p.Reason
			}
			fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s\n", p.Key, dash(p.Current), dec, dash(p.Seat), dash(p.Priority), dash(p.QitemID))
		}
		tw.Flush()
		fmt.Fprintf(w, "dry-run: fetched=%d (queue and state unchanged)\n", rep.Fetched)
		return
	}
	fmt.Fprintf(w, "fetched=%d dispatched=%d rounds=%d label_sync=%d unrouted=%d held=%d failed(total)=%d\n",
		rep.Fetched, rep.Dispatched, rep.Rounds, rep.LabelSync, rep.Unrouted, rep.Held, rep.Failed)
	if rep.Closures > 0 {
		fmt.Fprintf(w, "closures_notified=%d\n", rep.Closures)
	}
}

func dash(s string) string {
	if s == "" {
		return "-"
	}
	return s
}

func cmdStatus(o *core.Orchestrator, args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("status", flag.ContinueOnError)
	fs.SetOutput(stderr)
	issue := fs.String("issue", "", "only this issue (N, #N, owner/repo#N)")
	asJSON := fs.Bool("json", false, "JSON output")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	st, err := o.Store.Load()
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		if errors.Is(err, store.ErrCorrupt) {
			return 4
		}
		return 1
	}
	entries := st.Sorted()
	if *issue != "" {
		k, err := core.ResolveKey(st, *issue)
		if err != nil {
			fmt.Fprintln(stderr, "error:", err)
			return 1
		}
		entries = []*store.Entry{st.Issues[k]}
	}
	if *asJSON {
		// Payload bodies are omitted from status output.
		type view struct {
			store.Entry
			Payload any `json:"payload,omitempty"`
		}
		out := make([]view, 0, len(entries))
		for _, e := range entries {
			out = append(out, view{Entry: *e})
		}
		enc := json.NewEncoder(stdout)
		enc.SetIndent("", "  ")
		_ = enc.Encode(out)
		return 0
	}
	if o.Labels == nil {
		fmt.Fprintf(stdout, "라벨 동기화 꺼짐(%s → %s): write_token_env 미설정 또는 값 없음\n", o.Cfg.ReadyLabel, o.Cfg.InProgressLabel)
	}
	tw := tabwriter.NewWriter(stdout, 0, 2, 2, ' ', 0)
	fmt.Fprintln(tw, "ISSUE\tSTATE\tROUND\tSEAT\tPRIO\tQITEM\tTRIES\tQUEUE\tSTARTED\tCLOSURE\tNOTE")
	for _, e := range entries {
		q := dash(e.QueueState)
		if rigq.Closed(e.QueueState) {
			q = "closed:" + e.QueueState + " (not completed)"
		}
		if e.Overdue {
			q += " (OVERDUE)"
		}
		note := e.Reason
		if note == "" {
			note = e.LastError
		}
		if !e.ClosedAt.IsZero() { // #35
			c := "closed:" + e.ClosedReason
			if e.NotifiedClosedAt.Equal(e.ClosedAt) && !e.ClosedNotifiedAt.IsZero() {
				c += " (notified " + e.ClosedNotifiedAt.Format("01-02 15:04Z") + ")"
			} else {
				c += " (notice pending)"
			}
			if note == "" {
				note = c
			} else {
				note = c + "; " + note
			}
		}
		if note == "" && e.Wait != "" {
			note = "대기: " + e.Wait
		}
		round, started := "-", "-"
		if n := len(e.Rounds); n > 0 {
			r := e.Rounds[n-1]
			round = fmt.Sprintf("%d %s→%s", r.N, shortSeat(r.PrevSeat), shortSeat(r.Seat))
			started = "no"
			if r.Started {
				started = "yes"
			}
			if r.LabelSync == "done" {
				started += "+label"
			}
		}
		if len(note) > 80 {
			cut := 80
			for cut > 0 && !utf8.RuneStart(note[cut]) {
				cut-- // never split a multi-byte (Korean) character
			}
			note = note[:cut] + "…"
		}
		fmt.Fprintf(tw, "%s\t%s\t%s\t%s\t%s\t%s\t%d\t%s\t%s\t%s\t%s\n", e.Key, e.State, round, dash(e.Seat), dash(e.Priority),
			dash(e.QitemID), e.Attempts, q, started, dash(e.ClosureReason), strings.ReplaceAll(note, "\n", " "))
	}
	tw.Flush()
	return 0
}

// shortSeat drops the @rig suffix for the ROUND column.
func shortSeat(s string) string {
	if s == "" {
		return "-"
	}
	if i := strings.Index(s, "@"); i > 0 {
		return s[:i]
	}
	return s
}

func cmdLogs(cfg *config.Config, args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("logs", flag.ContinueOnError)
	fs.SetOutput(stderr)
	issue := fs.String("issue", "", "issue number or key")
	since := fs.Duration("since", 0, "only entries newer than this (e.g. 1h)")
	level := fs.String("level", "", "minimum level: info|warn|error")
	asJSON := fs.Bool("json", false, "raw JSON lines")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	if *level != "" && !logx.ValidLevel(*level) {
		fmt.Fprintln(stderr, "error: --level must be info|warn|error")
		return 2
	}
	f := logx.Filter{Issue: *issue, MinLevel: *level}
	if *since > 0 {
		f.Since = time.Now().Add(-*since)
	}
	entries, bad, err := logx.Read(cfg.LogDir, f)
	if err != nil {
		fmt.Fprintln(stderr, "error:", err)
		return 1
	}
	for _, e := range entries {
		if *asJSON {
			b, _ := json.Marshal(e)
			fmt.Fprintln(stdout, string(b))
			continue
		}
		line := fmt.Sprintf("%s %-5s %-20s %s", e.Time.Format(time.RFC3339), e.Level, e.Event, e.Issue)
		if e.Msg != "" {
			line += " " + e.Msg
		}
		for k, v := range e.Fields {
			line += fmt.Sprintf(" %s=%s", k, v)
		}
		fmt.Fprintln(stdout, line)
	}
	if bad > 0 {
		fmt.Fprintf(stderr, "warning: %d unparseable log lines skipped\n", bad)
	}
	return 0
}
