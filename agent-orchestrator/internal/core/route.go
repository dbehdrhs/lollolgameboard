package core

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sort"
	"strings"

	"lollolfc.local/agent-orchestrator/internal/config"
	"lollolfc.local/agent-orchestrator/internal/ghclient"
)

// Key is the idempotency key. updated_at is deliberately not part of it.
func Key(owner, repo string, number int) string {
	return fmt.Sprintf("gh:%s/%s#%d", strings.ToLower(owner), strings.ToLower(repo), number)
}

// MaxIDLen bounds generated qitem ids.
const MaxIDLen = 96

const idPrefix = "qitem-gh-"

func sanitize(s string) string {
	var b strings.Builder
	dash := false
	for _, r := range strings.ToLower(s) {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			b.WriteRune(r)
			dash = false
		} else if !dash {
			b.WriteByte('-')
			dash = true
		}
	}
	return strings.Trim(b.String(), "-")
}

// QitemID is deterministic in (owner, repo, number, generation):
//
//	qitem-gh-{owner}-{repo}-{hash10}-{number}[-r{generation}]
//
// Allowed characters are [a-z0-9-]. The readable owner/repo part is lossy
// ("match-dev"/"application" and "match"/"dev-application" read the same),
// so a 10-hex SHA-256 of the exact lowercased "owner/repo" is ALWAYS
// included; uniqueness comes from the hash, not from the readable part.
// The readable part is truncated to keep the id within MaxIDLen.
func QitemID(owner, repo string, number, generation int) string {
	lo, lr := strings.ToLower(owner), strings.ToLower(repo)
	sum := sha256.Sum256([]byte(lo + "/" + lr))
	h := hex.EncodeToString(sum[:])[:10]
	suffix := fmt.Sprintf("-%s-%d", h, number)
	if generation > 0 {
		suffix += fmt.Sprintf("-r%d", generation)
	}
	name := sanitize(lo) + "-" + sanitize(lr)
	if budget := MaxIDLen - len(idPrefix) - len(suffix); len(name) > budget {
		name = strings.TrimRight(name[:budget], "-")
	}
	name = strings.Trim(name, "-")
	if name == "" {
		name = "repo" // non-ASCII names sanitize to nothing; the hash still identifies them
	}
	return idPrefix + name + suffix
}

// Decision is the routing outcome for one issue.
type Decision struct {
	Seat     string
	Priority string
	Reason   string // non-empty => unrouted
}

func hasLabel(labels []string, want string) bool {
	for _, l := range labels {
		if strings.EqualFold(l, want) {
			return true
		}
	}
	return false
}

// Route applies assignee→seat and priority-label rules. Any ambiguity
// yields an unrouted decision; there is no default seat.
func Route(cfg *config.Config, iss ghclient.Issue) Decision {
	if !hasLabel(iss.Labels, cfg.ReadyLabel) {
		return Decision{Reason: "label " + cfg.ReadyLabel + " missing"}
	}
	if len(iss.Assignees) == 0 {
		return Decision{Reason: "no assignee"}
	}
	seats := map[string]bool{}
	var unmapped []string
	for _, a := range iss.Assignees {
		seat, ok := lookupFold(cfg.AssigneeSeats, a)
		if !ok {
			unmapped = append(unmapped, a)
			continue
		}
		seats[seat] = true
	}
	if len(unmapped) > 0 {
		return Decision{Reason: "assignee not in assignee_seats: " + strings.Join(unmapped, ",")}
	}
	if len(seats) > 1 {
		return Decision{Reason: "assignees map to multiple seats: " + strings.Join(keys(seats), ",")}
	}
	var seat string
	for s := range seats {
		seat = s
	}
	var plabels []string
	priority := "routine"
	for _, l := range iss.Labels {
		if p, ok := lookupFold(cfg.PriorityLabels, l); ok {
			plabels = append(plabels, l)
			priority = p
		}
	}
	if len(plabels) > 1 {
		return Decision{Reason: "multiple priority labels: " + strings.Join(plabels, ",")}
	}
	return Decision{Seat: seat, Priority: priority}
}

func lookupFold(m map[string]string, k string) (string, bool) {
	if v, ok := m[k]; ok {
		return v, true
	}
	for mk, v := range m {
		if strings.EqualFold(mk, k) {
			return v, true
		}
	}
	return "", false
}

func keys(m map[string]bool) []string {
	out := make([]string, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

// BuildBody renders the queue row body.
func BuildBody(iss ghclient.Issue, key, qitemID string, generation int) string {
	var b strings.Builder
	fmt.Fprintf(&b, "# GitHub 이슈 배정: %s/%s#%d\n\n", iss.Owner, iss.Repo, iss.Number)
	fmt.Fprintf(&b, "- 제목: %s\n", oneLine(iss.Title, 200))
	fmt.Fprintf(&b, "- URL: %s\n", iss.HTMLURL)
	fmt.Fprintf(&b, "- 번호: %d\n", iss.Number)
	fmt.Fprintf(&b, "- 라벨: %s\n", strings.Join(iss.Labels, ", "))
	fmt.Fprintf(&b, "- 담당자: %s\n", strings.Join(iss.Assignees, ", "))
	fmt.Fprintf(&b, "- 멱등 키: %s (generation %d)\n", key, generation)
	fmt.Fprintf(&b, "- qitemId: %s\n\n", qitemID)
	b.WriteString("## 본문 요약\n")
	sum := summarize(iss.Body, 800)
	if sum == "" {
		sum = "(본문 없음)"
	}
	b.WriteString(sum + "\n\n")
	b.WriteString("---\n이 row는 agent-orchestrator가 만들었다. 명세·완료 기준은 위 이슈 URL이 원본이다. orchestrator는 GitHub를 바꾸지 않는다.\n")
	return b.String()
}

// Summary is the one-line row subject.
func Summary(iss ghclient.Issue) string {
	return oneLine(fmt.Sprintf("GH %s/%s#%d: %s", iss.Owner, iss.Repo, iss.Number, iss.Title), 140)
}

func oneLine(s string, max int) string {
	s = strings.Join(strings.Fields(s), " ")
	return truncRunes(s, max)
}

func summarize(s string, max int) string {
	s = strings.Map(func(r rune) rune {
		if r == '\n' || r == '\t' || r >= 0x20 && r != 0x7f {
			return r
		}
		return -1
	}, strings.ReplaceAll(s, "\r\n", "\n"))
	return truncRunes(strings.TrimSpace(s), max)
}

func truncRunes(s string, max int) string {
	r := []rune(s)
	if len(r) <= max {
		return s
	}
	return string(r[:max]) + "…"
}
