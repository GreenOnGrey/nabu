//go:build integration

// This file is added only to a disposable nabu-core/internal/itest snapshot.
package itest

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"os"
	"testing"

	"github.com/google/uuid"

	"github.com/GreenOnGrey/nabu-core/internal/domain"
	"github.com/GreenOnGrey/nabu-core/internal/platform/events"
)

// TestNabuQueueWire feeds the web consumer the actual SSE frames for a cancellation
// and the next turn. Keep the expected IDs independent of the event payloads.
func TestNabuQueueWire(t *testing.T) {
	ctx := context.Background()
	r := newChatRig(t)
	owner := newUser(t, "wire-"+uuid.NewString()+"@example.org")
	other := newUser(t, "other-"+uuid.NewString()+"@example.org")
	conv, err := r.api.Store.Main(ctx, owner)
	if err != nil {
		t.Fatal(err)
	}
	busy := running(t, conv.ID)
	post := func(text string) uuid.UUID {
		t.Helper()
		m, err := r.api.Post(ctx, owner, nil, text, domain.ChannelWeb, nil, nil, nil)
		if err != nil || !m.Queued {
			t.Fatalf("QUE-03: expected a waiting message, got %v", err)
		}
		return m.ID
	}
	a, b := post("AlphaQueued"), post("BetaQueued")
	if err := r.api.CancelQueued(ctx, other, a); !isCodeErr(err, "not_found") {
		t.Fatalf("QUE-08: a different user should get not_found, got %v", err)
	}
	if err := r.api.CancelQueued(ctx, owner, a); err != nil {
		t.Fatal(err)
	}
	if _, err := pool.Exec(ctx, "UPDATE messages SET status = 'done' WHERE id = $1", busy); err != nil {
		t.Fatal(err)
	}
	r.drain()

	var frames []events.Event
	r.ev.mu.Lock()
	defer r.ev.mu.Unlock()
	for _, e := range r.ev.evs {
		if e.Type != "message.created" && e.Type != "message.cancelled" {
			continue
		}
		var payload struct {
			ID, ConversationID, ReplyTo uuid.UUID
			Role                        string
		}
		data, err := json.Marshal(e.Data)
		if err != nil || json.Unmarshal(data, &payload) != nil {
			t.Fatal("invalid event data")
		}
		if e.Type == "message.created" && payload.Role == "user" {
			continue
		}
		if e.UserID == nil || *e.UserID != owner || payload.ConversationID != conv.ID {
			t.Fatal("wrong owner or conversation")
		}
		if e.Type == "message.cancelled" && payload.ID != a {
			t.Fatal("QUE-07: wrong cancellation id")
		}
		if e.Type == "message.created" && (payload.Role != "assistant" || payload.ReplyTo != b) {
			t.Fatal("QUE-10: wrong assistant reply")
		}
		frames = append(frames, e)
	}
	if len(frames) != 2 || frames[0].Type != "message.cancelled" || frames[1].Type != "message.created" {
		t.Fatal("expected exactly one cancellation followed by one assistant reply")
	}

	// Stream writes its initial replay before checking the request context.
	req := httptest.NewRequest("GET", "/api/v1/events", nil)
	stopped, cancel := context.WithCancel(ctx)
	cancel()
	res := httptest.NewRecorder()
	events.Stream(res, req.WithContext(stopped), &events.Subscriber{}, frames)
	wire, err := json.Marshal(map[string]any{
		"conversationId": conv.ID, "cancelled": a, "started": b, "sse": res.Body.String(),
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(os.Getenv("NABU_DEV_WIRE"), wire, 0600); err != nil {
		t.Fatal(err)
	}
}
