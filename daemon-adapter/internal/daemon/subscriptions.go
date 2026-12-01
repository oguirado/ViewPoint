package daemon

// [TARGET, unit decision] Subscriptions share session lifetime and the profile's
// publisher. Unsubscribe and destroy drain before replying or reclaiming frames.
import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"sync"

	"metaviewer/daemon-adapter/internal/capsule"
	"metaviewer/daemon-adapter/internal/cli"
	"metaviewer/daemon-adapter/internal/frames"
	"metaviewer/daemon-adapter/internal/ipc"
)

func unsubscribeSurface(subs map[string]*frames.Subscriptions) func(context.Context, string) error {
	return func(ctx context.Context, surfaceID string) error {
		for _, sub := range subs {
			if err := sub.Unsubscribe(ctx, surfaceID); err != nil {
				return err
			}
		}
		return nil
	}
}

type subscriptionLock struct {
	sync.Mutex
	users int
}

type subscriptionLocks struct {
	mu      sync.Mutex
	entries map[string]*subscriptionLock
}

func (l *subscriptionLocks) acquire(id string) func() {
	l.mu.Lock()
	if l.entries == nil {
		l.entries = make(map[string]*subscriptionLock)
	}
	entry := l.entries[id]
	if entry == nil {
		entry = &subscriptionLock{}
		l.entries[id] = entry
	}
	entry.users++
	l.mu.Unlock()
	entry.Lock()
	return func() {
		entry.Unlock()
		l.mu.Lock()
		defer l.mu.Unlock()
		entry.users--
		if entry.users == 0 {
			delete(l.entries, id)
		}
	}
}

func subscriptionHandler(m *capsule.Manager, profiles map[string]capsule.Profile, subs map[string]*frames.Subscriptions, next ipc.Handler) ipc.Handler {
	var surfaces, aliases subscriptionLocks
	subscribe := func(ctx context.Context, sub *frames.Subscriptions, id string) error {
		return sub.SubscribeWithFence(ctx, id, func(epoch context.Context) (context.Context, func() error) {
			return m.OpenResidentCapture(epoch, id)
		})
	}
	fence := func(ctx context.Context, e ipc.Envelope, ids []string, refuse func(error) ([]json.RawMessage, error)) ([]json.RawMessage, error) {
		// Alias resolution supplies sorted IDs so overlapping fences acquire
		// the surface locks in the same order.
		for _, id := range ids {
			release := surfaces.acquire(id)
			defer release()
		}
		active := make(map[string][]*frames.Subscriptions)
		for _, id := range ids {
			for _, sub := range subs {
				if sub.IsSubscribed(id) {
					active[id] = append(active[id], sub)
				}
				if err := sub.Unsubscribe(ctx, id); err != nil {
					return refuse(err)
				}
			}
		}
		events, err := next(ctx, e)
		// Restore only previously admitted subscriptions. The cancelled capture
		// epoch, including its helper, is gone before the authority call above.
		for id, subscriptions := range active {
			if _, bindingErr := m.SubscriptionBinding(id); bindingErr != nil {
				continue
			}
			for _, sub := range subscriptions {
				if restartErr := subscribe(context.WithoutCancel(ctx), sub, id); restartErr != nil {
					fmt.Fprintf(os.Stderr, "adapter: subscription restart for %.128s: %v\n", id, restartErr)
				}
			}
		}
		return events, err
	}

	return func(ctx context.Context, e ipc.Envelope) ([]json.RawMessage, error) {
		var q capsule.Request
		if err := json.Unmarshal(e.Body, &q); err != nil {
			return nil, err
		}
		if q.Schema == roleSwitchSchema {
			request, err := parseRoleSwitch(e)
			if err != nil {
				return nil, err
			}
			return fence(ctx, e, []string{request.SurfaceID}, func(err error) ([]json.RawMessage, error) {
				return []json.RawMessage{roleSwitchReply(request, err)}, nil
			})
		}
		fail := func(err error) ([]json.RawMessage, error) { return wireFailure(e, q, err) }
		if q.Schema != "surface_request/v0.2" && q.Schema != "surface_request/v0.1" {
			return next(ctx, e)
		}
		switch q.Op {
		case "take_control":
			var p struct {
				SurfaceID string `json:"surface_id"`
				Owner     string `json:"owner"`
			}
			if err := cli.ParseLine(q.Params, 1<<20, &p); err != nil {
				return fail(err)
			}
			if p.SurfaceID == "" || p.Owner != "human" {
				return fail(&cli.Fault{Code: "POLICY", Detail: "human takeover requires a surface and human ownership"})
			}
			return fence(ctx, e, []string{p.SurfaceID}, fail)
		case "destroy", "view", "login", "frame_subscribe", "frame_unsubscribe":
		default:
			return next(ctx, e)
		}
		var p struct {
			SurfaceID string `json:"surface_id"`
		}
		if err := cli.ParseLine(q.Params, 1<<20, &p); err != nil {
			return fail(err)
		}
		if p.SurfaceID == "" {
			return fail(&cli.Fault{Code: "usage", Detail: "surface_id required"})
		}
		switch q.Op {
		case "destroy":
			release := surfaces.acquire(p.SurfaceID)
			defer release()
			// BeforeDestroy drains only after the manager admits destruction.
			return next(ctx, e)
		case "frame_unsubscribe":
			release := surfaces.acquire(p.SurfaceID)
			defer release()
			if err := unsubscribeSurface(subs)(ctx, p.SurfaceID); err != nil {
				return fail(err)
			}
			return nil, nil
		case "view", "login":
			// An unbound alias can become bound during dispatch. Its reservation
			// blocks admissions for that container without delaying other fences.
			release := aliases.acquire(p.SurfaceID)
			defer release()
			return fence(ctx, e, m.ViewCaptureSurfaces(p.SurfaceID), fail)
		}
		b, err := m.SubscriptionBinding(p.SurfaceID)
		if err != nil {
			return fail(err)
		}
		releaseAlias := aliases.acquire(b.Container)
		defer releaseAlias()
		releaseSurface := surfaces.acquire(p.SurfaceID)
		defer releaseSurface()
		current, err := m.SubscriptionBinding(p.SurfaceID)
		if err != nil {
			return fail(err)
		}
		if current.Container != b.Container {
			return fail(&cli.Fault{Code: "surface", Detail: "subscription binding changed during admission"})
		}
		b = current
		// Native xpra owns human input and presentation. A verified-frame
		// subscription is also needed by recording; it grants no input rights.
		profile, ok := profiles[b.Surface.ProfileID]
		if !ok {
			profile, ok = m.ProfileFor(b.Surface.ProfileID)
		}
		sub := subs[profile.RAMRoot]
		if !ok || sub == nil {
			return fail(configuration("subscription publisher required"))
		}
		if err := subscribe(ctx, sub, p.SurfaceID); err != nil {
			return fail(err)
		}
		return nil, nil
	}
}
