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

func isPriority(s string) bool {
	for _, p := range priorityLabels {
		if s == p {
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

// ReadyProblems checks a whole issue against the READY rules.
func ReadyProblems(is Issue) []string {
	probs := ValidateSpec(is.Body)
	if len(is.Assignees) != 1 {
		probs = append(probs, fmt.Sprintf("담당자가 정확히 1명이어야 한다(지금 %d명)", len(is.Assignees)))
	}
	n := 0
	for _, l := range is.Labels {
		if isPriority(l.Name) {
			n++
		}
	}
	if n != 1 {
		probs = append(probs, fmt.Sprintf("우선순위 라벨(P0/P1/P2)이 정확히 1개여야 한다(지금 %d개)", n))
	}
	if is.State != "" && is.State != "open" {
		probs = append(probs, "닫힌 이슈다")
	}
	return probs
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
