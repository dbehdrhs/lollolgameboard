package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"regexp"
	"strings"
)

// Priority labels, highest first. Exactly one may be on a READY issue.
var priorityLabels = []string{"P0", "P1", "P2"}

const readyLabel = "READY"

// inProgressLabel replaces READY while the assigned seat is working on the current round.
const inProgressLabel = "progress"

// sameLabel compares label names the way the orchestrator does: surrounding spaces and
// letter case are ignored (GitHub label names are case-insensitively unique per repo).
func sameLabel(a, b string) bool {
	return strings.EqualFold(strings.TrimSpace(a), strings.TrimSpace(b))
}

func isPriority(s string) bool {
	for _, p := range priorityLabels {
		if sameLabel(s, p) {
			return true
		}
	}
	return false
}

// Required spec sections (see docs/pm-workflow.md §1).
var requiredSections = []string{"목적", "완료 기준"}

var headingRe = regexp.MustCompile(`(?m)^##[ \t]+(.+?)[ \t]*$`)

// sections splits a markdown body into "## heading" → content.
func sections(body string) map[string]string {
	out := map[string]string{}
	idx := headingRe.FindAllStringSubmatchIndex(body, -1)
	for k, m := range idx {
		name := strings.TrimSpace(body[m[2]:m[3]])
		end := len(body)
		if k+1 < len(idx) {
			end = idx[k+1][0]
		}
		out[name] = body[m[1]:end]
	}
	return out
}

// ValidateSpec returns the problems that stop an issue body from being READY.
func ValidateSpec(body string) []string {
	var probs []string
	sec := sections(body)
	for _, name := range requiredSections {
		content, ok := sec[name]
		if !ok {
			probs = append(probs, fmt.Sprintf("'## %s' 절이 없다", name))
			continue
		}
		if strings.TrimSpace(stripComments(content)) == "" {
			probs = append(probs, fmt.Sprintf("'## %s' 절이 비어 있다", name))
		}
	}
	if c, ok := sec["완료 기준"]; ok {
		hasItem := false
		for _, line := range strings.Split(c, "\n") {
			t := strings.TrimSpace(line)
			if (strings.HasPrefix(t, "- ") || strings.HasPrefix(t, "* ")) && len(strings.TrimSpace(t[2:])) > 0 {
				hasItem = true
			}
		}
		if !hasItem {
			probs = append(probs, "'## 완료 기준'에 검증 항목(- …)이 없다")
		}
	}
	return probs
}

var commentRe = regexp.MustCompile(`(?s)<!--.*?-->`)

func stripComments(s string) string { return commentRe.ReplaceAllString(s, "") }

// Role labels route a READY issue to a seat (orchestrator role_label_seats).
var agentRoles = map[string]string{"dev": "agent:dev", "reviewer": "agent:reviewer", "pm": "agent:pm"}

// holdLabel keeps a READY issue from being dispatched until it is removed.
const holdLabel = "needs-user"

func isAgentLabel(s string) bool {
	for _, l := range agentRoles {
		if sameLabel(s, l) {
			return true
		}
	}
	return false
}

// ReadyProblems checks a whole issue against the READY rules:
// a complete spec, exactly one priority label, and a route — exactly one agent:* role
// label, or (with no role label) exactly one assignee. Whether a role label and an
// assignee point at the same seat is decided by the orchestrator's mapping, which this
// tool does not know; it only warns (see ReadyWarnings).
func ReadyProblems(is Issue) []string {
	probs := ValidateSpec(is.Body)
	roles := 0
	prios := 0
	for _, l := range is.Labels {
		if isAgentLabel(l.Name) {
			roles++
		}
		if isPriority(l.Name) {
			prios++
		}
	}
	switch {
	case roles > 1:
		probs = append(probs, fmt.Sprintf("역할 라벨(agent:dev/reviewer/pm)은 1개만 붙인다(지금 %d개)", roles))
	case roles == 0 && len(is.Assignees) != 1:
		probs = append(probs, fmt.Sprintf("역할 라벨 1개 또는 담당자 정확히 1명이 필요하다(역할 0개, 담당 %d명)", len(is.Assignees)))
	}
	if prios != 1 {
		probs = append(probs, fmt.Sprintf("우선순위 라벨(P0/P1/P2)이 정확히 1개여야 한다(지금 %d개)", prios))
	}
	if is.State != "" && is.State != "open" {
		probs = append(probs, "닫힌 이슈다")
	}
	return probs
}

// ReadyWarnings are not blocking but change what the orchestrator will do.
func ReadyWarnings(is Issue) []string {
	var w []string
	if is.HasLabel(holdLabel) {
		w = append(w, "'"+holdLabel+"' 라벨이 있어 READY여도 orchestrator가 보류한다")
	}
	roles := 0
	for _, l := range is.Labels {
		if isAgentLabel(l.Name) {
			roles++
		}
	}
	if roles == 1 && len(is.Assignees) > 0 {
		w = append(w, "역할 라벨과 담당자가 함께 있다. 두 좌석이 다르면 orchestrator가 unrouted로 보류한다")
	}
	return w
}

// specMarker is a stable id for a (title, spec) pair, stored in the issue body
// as an HTML comment so a re-run of `create` can find the issue it already made.
func specMarker(title, body string) string {
	sum := sha256.Sum256([]byte(strings.TrimSpace(title) + "\n" + strings.TrimSpace(body)))
	return "pm-spec-id: " + hex.EncodeToString(sum[:8])
}

func withMarker(body, marker string) string {
	return strings.TrimRight(body, "\n") + "\n\n<!-- " + marker + " -->\n"
}

// Handoff comments carry a machine-readable marker the orchestrator also reads:
//
//	<!-- pm-handoff: v2 to=agent:reviewer key=0123456789abcdef -->
//
// key = hash(issue, target role, note). A handoff is a retry (not re-posted) only when
// the LATEST handoff comment on the issue has the same key. A new round with the same
// role and the same note is still a new handoff, because a round trip always has an
// intervening handoff to another role.
const handoffPrefix = "pm-handoff:"

func handoffKey(repo string, n int, toLabel, note string) string {
	sum := sha256.Sum256([]byte(fmt.Sprintf("%s#%d\n%s\n%s", repo, n, strings.ToLower(strings.TrimSpace(toLabel)), strings.TrimSpace(note))))
	return hex.EncodeToString(sum[:8])
}

func handoffMarker(toLabel, key string) string {
	return fmt.Sprintf("%s v2 to=%s key=%s", handoffPrefix, strings.ToLower(strings.TrimSpace(toLabel)), key)
}
