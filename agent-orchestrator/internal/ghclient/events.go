package ghclient

import (
	"context"
	"fmt"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// Event is one issue event (only labeled / unlabeled are kept).
// Event IDs are a different number space from comment IDs: never compare
// the two by size. Order across them only by CreatedAt (GitHub server time).
type Event struct {
	ID        int64
	Event     string // "labeled" | "unlabeled"
	Label     string
	CreatedAt time.Time
}

// EventLister lists an issue's label events (#24).
type EventLister interface {
	ListEvents(ctx context.Context, owner, repo string, number int) ([]Event, error)
}

type apiEvent struct {
	ID    int64  `json:"id"`
	Event string `json:"event"`
	Label *struct {
		Name string `json:"name"`
	} `json:"label"`
	CreatedAt time.Time `json:"created_at"`
}

// ListEvents pages through /issues/N/events (same-origin links only) and
// keeps labeled/unlabeled events. Any page error fails the whole call, so a
// caller never decides on a partial history.
func (c *Client) ListEvents(ctx context.Context, owner, repo string, number int) ([]Event, error) {
	base, err := c.base()
	if err != nil {
		return nil, err
	}
	next := fmt.Sprintf("%s/repos/%s/%s/issues/%d/events?per_page=100", strings.TrimRight(c.BaseURL, "/"),
		url.PathEscape(owner), url.PathEscape(repo), number)
	maxPages := c.MaxPages
	if maxPages <= 0 {
		maxPages = 50
	}
	var out []Event
	for page := 0; next != ""; page++ {
		if page >= maxPages {
			return nil, ErrTooManyPages
		}
		if !sameOrigin(base, next) {
			return nil, fmt.Errorf("%w: %s", ErrForeignOrigin, redactQuery(next))
		}
		var items []apiEvent
		link, err := c.call(ctx, base, http.MethodGet, next, nil, &items)
		if err != nil {
			return nil, err
		}
		for _, it := range items {
			if (it.Event != "labeled" && it.Event != "unlabeled") || it.Label == nil {
				continue
			}
			out = append(out, Event{ID: it.ID, Event: it.Event, Label: it.Label.Name, CreatedAt: it.CreatedAt})
		}
		next = ""
		if m := nextLinkRe.FindStringSubmatch(link); m != nil {
			next = m[1]
		}
	}
	return out, nil
}
