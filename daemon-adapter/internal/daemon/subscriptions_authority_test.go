package daemon

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/capsule"
	"metaviewer/daemon-adapter/internal/frames"
	"metaviewer/daemon-adapter/internal/ipc"
)

func authorityRequest(op, id string) ipc.Envelope {
	body := fmt.Sprintf(`{"schema":"surface_request/v0.2","op":%q,"params":{"surface_id":%q}}`, op, id)
	switch op {
	case "take_control":
		body = fmt.Sprintf(`{"schema":"surface_request/v0.2","op":"take_control","params":{"surface_id":%q,"owner":"human"}}`, id)
	case "SwitchRole":
		body = fmt.Sprintf(`{"schema":%q,"request_id":"switch","surface_id":%q,"role":"agent"}`, roleSwitchSchema, id)
	}
	return ipc.Envelope{Body: json.RawMessage(body), From: ipc.Endpoint{Component: "core"}}
}

func authorityWait(t *testing.T, signal <-chan struct{}, what string) {
	t.Helper()
	select {
	case <-signal:
	case <-time.After(2 * time.Second):
		t.Fatalf("%s did not happen", what)
	}
}

func TestViewLoginFenceAliasDuringAdmission(t *testing.T) {
	for _, op := range []string{"view", "login"} {
		t.Run(op, func(t *testing.T) {
			ctx := context.Background()
			m, profiles, root := programSubscriptionFixture(t, "human")
			pub, err := frames.NewPublisher(frames.PublishConfig{RAMRoot: root, MaxFrameBytes: 8192, MaxPixels: 2, MaxSurfaces: 1})
			if err != nil {
				t.Fatal(err)
			}
			defer pub.Close()
			source := &programSubscriptionSource{entered: make(chan string, 1)}
			sub, err := frames.NewSubscriptions(ctx, frames.SubscriptionConfig{MaxSubscriptions: 1, PollInterval: time.Millisecond, CaptureTimeout: time.Second, ShutdownTimeout: time.Second}, source, pub, func(context.Context, json.RawMessage) error { return nil })
			if err != nil {
				t.Fatal(err)
			}
			defer sub.Close(ctx)

			alias := "srf-id-static-browser"
			var id string
			entered, release := make(chan struct{}), make(chan struct{})
			var releaseOnce sync.Once
			defer releaseOnce.Do(func() { close(release) })
			h := subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
				close(entered)
				<-release
				if b, err := m.SubscriptionBinding(id); err != nil || b.Container != alias || sub.IsSubscribed(id) {
					return nil, fmt.Errorf("authority dispatch resolved alias with unchecked subscription %q", id)
				}
				return nil, nil
			})
			authorityDone := make(chan error, 1)
			go func() {
				_, err := h(ctx, authorityRequest(op, alias))
				authorityDone <- err
			}()
			authorityWait(t, entered, "unbound alias dispatch")
			id = subscriptionSurface(t, m, "browser", "static-browser")
			admissionStarted, admissionDone := make(chan struct{}), make(chan error, 1)
			go func() {
				close(admissionStarted)
				_, err := subscribeProgramTest(h, id)
				admissionDone <- err
			}()
			authorityWait(t, admissionStarted, "subscription request")
			select {
			case err := <-admissionDone:
				t.Errorf("subscription admitted before alias dispatch completed: %v", err)
				releaseOnce.Do(func() { close(release) })
				if err := <-authorityDone; err != nil {
					t.Error(err)
				}
				return
			case <-time.After(150 * time.Millisecond):
			}
			releaseOnce.Do(func() { close(release) })
			if err := <-authorityDone; err != nil {
				t.Fatal(err)
			}
			if err := <-admissionDone; err != nil {
				t.Fatal(err)
			}
			if !sub.IsSubscribed(id) {
				t.Fatal("subscription did not admit after alias dispatch")
			}
		})
	}
}

type delayedAuthorityFrame struct {
	binding capsule.Binding
	frame   capsule.NativeFrame
	taken   sync.Once
}

func (s *delayedAuthorityFrame) Capture(ctx context.Context, _ string) (capsule.Binding, capsule.NativeFrame, error) {
	first := false
	s.taken.Do(func() { first = true })
	if first {
		return s.binding, s.frame, nil
	}
	<-ctx.Done()
	return capsule.Binding{}, capsule.NativeFrame{}, ctx.Err()
}

type reboundAuthorityRunner struct {
	starts int
}

func (r *reboundAuthorityRunner) Run(_ context.Context, argv []string, _ []byte) ([]byte, error) {
	switch argv[1] {
	case "start":
		r.starts++
		return []byte(fmt.Sprintf(`{"kind":"browser","container":"srf-id-rebound","run_id":"run-rebound-%d","windows":[{"id":"w1","w":2,"h":1}]}`, r.starts)), nil
	case "stop":
		return []byte(`{"stopped":"srf-id-rebound","removed_verified":true}`), nil
	default:
		return nil, fmt.Errorf("unexpected native operation %q", argv[1])
	}
}

func TestAuthorityDrainsDelayedFrameRef(t *testing.T) {
	for _, scenario := range []struct {
		op, name string
		lost     bool
		rebound  bool
	}{
		{op: "take_control", name: "take_control"},
		{op: "SwitchRole", name: "SwitchRole"},
		{op: "view", name: "view"},
		{op: "login", name: "login"},
		{op: "view", name: "lost-view-alias", lost: true},
		{op: "login", name: "lost-login-alias", lost: true},
		{op: "view", name: "rebound-view-alias", rebound: true},
		{op: "login", name: "rebound-login-alias", rebound: true},
	} {
		t.Run(scenario.name, func(t *testing.T) {
			op := scenario.op
			ctx := context.Background()
			m, profiles, root := programSubscriptionFixture(t, "human")
			if scenario.rebound {
				var err error
				m, err = capsule.NewManager(capsule.Config{BinDir: t.TempDir(), Profiles: profiles, MaxSurfaces: 2, MaxOutputBytes: 8192, Timeout: time.Second, OriginNS: 100}, &reboundAuthorityRunner{}, func() uint64 { return 200 })
				if err != nil {
					t.Fatal(err)
				}
			}
			id := subscriptionSurface(t, m, "browser", "static-browser")
			b, err := m.SubscriptionBinding(id)
			if err != nil {
				t.Fatal(err)
			}
			path, digest := writeTestPNG(t, root)
			if err := os.MkdirAll(b.FramesRoot, 0700); err != nil {
				t.Fatal(err)
			}
			target := filepath.Join(b.FramesRoot, "held.png")
			if path != target {
				if err := os.Rename(path, target); err != nil {
					t.Fatal(err)
				}
			}
			pub, err := frames.NewPublisher(frames.PublishConfig{RAMRoot: root, MaxFrameBytes: 8192, MaxPixels: 2, MaxSurfaces: 1})
			if err != nil {
				t.Fatal(err)
			}
			defer pub.Close()
			source := &delayedAuthorityFrame{binding: b, frame: capsule.NativeFrame{Path: target, Seq: 1, Width: 2, Height: 1, TSNS: 1, SHA256RGB24: digest, Generation: b.Container, Window: &capsule.Window{ID: b.Window, W: 2, H: 1}}}
			held, cancelled, release, delivered := make(chan struct{}), make(chan struct{}), make(chan struct{}), make(chan struct{})
			sub, err := frames.NewSubscriptions(ctx, frames.SubscriptionConfig{MaxSubscriptions: 1, PollInterval: time.Millisecond, CaptureTimeout: 5 * time.Second, ShutdownTimeout: 2 * time.Second}, source, pub, func(c context.Context, body json.RawMessage) error {
				if !strings.Contains(string(body), `"event":"frame_ready"`) {
					return fmt.Errorf("expected frame_ready, received %s", body)
				}
				close(held)
				<-release
				if err := c.Err(); err != nil {
					close(cancelled)
					return err
				}
				close(delivered)
				return nil
			})
			if err != nil {
				t.Fatal(err)
			}
			defer sub.Close(ctx)
			var releaseOnce sync.Once
			defer releaseOnce.Do(func() { close(release) })
			if err := sub.Subscribe(ctx, id); err != nil {
				t.Fatal(err)
			}
			authorityWait(t, held, "handed-off reference held at delivery")
			if scenario.lost {
				if _, err := m.MarkLost(id, true); err != nil {
					t.Fatal(err)
				}
			}
			if scenario.rebound {
				// Retain an in-flight subscription across a direct manager destroy
				// and native container-name reuse. The replacement is active.
				body := json.RawMessage(fmt.Sprintf(`{"surface_id":%q}`, id))
				if _, err := m.Handle(ctx, capsule.Request{Schema: "surface_request/v0.2", Op: "destroy", Params: body}); err != nil {
					t.Fatal(err)
				}
				replacement := subscriptionSurface(t, m, "browser", "static-browser")
				current, err := m.SubscriptionBinding(replacement)
				if err != nil || replacement == id || current.Container != b.Container {
					t.Fatalf("expected distinct active binding on the same container: %+v, %v", current, err)
				}
			}
			enter := make(chan struct{})
			h := subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
				close(enter)
				select {
				case <-cancelled:
					return nil, nil
				default:
					return nil, fmt.Errorf("authority handler entered while old reference could still deliver")
				}
			})
			arg := id
			if op == "view" || op == "login" {
				arg = b.Container
			}
			done := make(chan error, 1)
			go func() {
				_, err := h(ctx, authorityRequest(op, arg))
				done <- err
			}()
			select {
			case <-enter:
				t.Error("authority handler entered before delayed reference was released")
			case <-time.After(150 * time.Millisecond):
			}
			releaseOnce.Do(func() { close(release) })
			select {
			case err := <-done:
				if err != nil {
					t.Error(err)
				}
			case <-time.After(2 * time.Second):
				t.Fatal("authority handler did not finish after frame release")
			}
			authorityWait(t, enter, "authority dispatch after drain")
			select {
			case <-delivered:
				t.Error("previous frame reference was delivered")
			default:
			}
		})
	}
}

type distinctAuthorityRunner struct{ programSubscriptionRunner }

func (r distinctAuthorityRunner) Run(ctx context.Context, argv []string, stdin []byte) ([]byte, error) {
	raw, err := r.programSubscriptionRunner.Run(ctx, argv, stdin)
	if err != nil {
		return nil, err
	}
	return []byte(strings.Replace(string(raw), `"run-fixture"`, fmt.Sprintf("%q", "run-"+argv[5]), 1)), nil
}

func TestAuthorityFenceDoesNotWaitForUnrelatedViewLogin(t *testing.T) {
	for _, op := range []string{"view", "login"} {
		t.Run(op, func(t *testing.T) {
			ctx := context.Background()
			_, profiles, root := programSubscriptionFixture(t, "agent")
			second := profiles["static-browser"]
			second.Display = ":112"
			profiles["other-browser"] = second
			m, err := capsule.NewManager(capsule.Config{BinDir: t.TempDir(), Profiles: profiles, MaxSurfaces: 2, MaxOutputBytes: 8192, Timeout: time.Second, OriginNS: 100},
				distinctAuthorityRunner{}, func() uint64 { return 200 })
			if err != nil {
				t.Fatal(err)
			}
			a := subscriptionSurface(t, m, "browser", "static-browser")
			b := subscriptionSurface(t, m, "browser", "other-browser")
			source := &programSubscriptionSource{entered: make(chan string, 2)}
			sub, err := frames.NewSubscriptions(ctx, frames.SubscriptionConfig{
				MaxSubscriptions: 2, PollInterval: time.Millisecond,
				CaptureTimeout: time.Second, ShutdownTimeout: time.Second,
			}, source, &frames.Publisher{}, func(context.Context, json.RawMessage) error { return nil })
			if err != nil {
				t.Fatal(err)
			}
			defer sub.Close(ctx)
			if err := sub.Subscribe(ctx, b); err != nil {
				t.Fatal(err)
			}
			select {
			case <-source.entered:
			case <-time.After(2 * time.Second):
				t.Fatal("unrelated surface capture did not start")
			}
			viewEntered, releaseView := make(chan struct{}), make(chan struct{})
			release := sync.OnceFunc(func() { close(releaseView) })
			defer release()
			h := subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(_ context.Context, e ipc.Envelope) ([]json.RawMessage, error) {
				if strings.Contains(string(e.Body), roleSwitchSchema) {
					if sub.IsSubscribed(b) {
						return nil, fmt.Errorf("unrelated surface had not drained")
					}
					return nil, nil
				}
				close(viewEntered)
				<-releaseView
				return nil, nil
			})
			viewDone, switchDone := make(chan error, 1), make(chan error, 1)
			go func() { _, err := h(ctx, authorityRequest(op, a)); viewDone <- err }()
			authorityWait(t, viewEntered, "first surface view or login")
			go func() { _, err := h(ctx, authorityRequest("SwitchRole", b)); switchDone <- err }()
			select {
			case err := <-switchDone:
				if err != nil {
					t.Error(err)
				}
			case <-time.After(500 * time.Millisecond):
				t.Error("role switch waited for an unrelated view or login")
				release()
				<-switchDone
			}
			release()
			if err := <-viewDone; err != nil {
				t.Error(err)
			}
		})
	}
}

func TestSwitchRoleFencesConcurrentAdmission(t *testing.T) {
	ctx := context.Background()
	m, profiles, root := programSubscriptionFixture(t, "human")
	id := subscriptionSurface(t, m, "browser", "static-browser")
	source := &programSubscriptionSource{entered: make(chan string, 2)}
	sub, err := frames.NewSubscriptions(ctx, frames.SubscriptionConfig{
		MaxSubscriptions: 1, PollInterval: time.Millisecond,
		CaptureTimeout: time.Second, ShutdownTimeout: time.Second,
	}, source, &frames.Publisher{}, func(context.Context, json.RawMessage) error { return nil })
	if err != nil {
		t.Fatal(err)
	}
	defer sub.Close(ctx)
	if err := sub.Subscribe(ctx, id); err != nil {
		t.Fatal(err)
	}
	<-source.entered
	entered, releaseSwitch := make(chan struct{}), make(chan struct{})
	release := sync.OnceFunc(func() { close(releaseSwitch) })
	defer release()
	h := subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
		close(entered)
		<-releaseSwitch
		if sub.IsSubscribed(id) {
			return nil, fmt.Errorf("capture was readmitted inside the old authority epoch")
		}
		return nil, nil
	})
	switched := make(chan error, 1)
	go func() { _, err := h(ctx, authorityRequest("SwitchRole", id)); switched <- err }()
	authorityWait(t, entered, "role change dispatch")
	admitted := make(chan error, 1)
	go func() {
		events, err := subscribeProgramTest(h, id)
		if err == nil && len(events) != 0 {
			err = fmt.Errorf("unexpected subscription response %s", events)
		}
		admitted <- err
	}()
	select {
	case err := <-admitted:
		t.Errorf("admission completed before role change: %v", err)
		release()
		if err := <-switched; err != nil {
			t.Error(err)
		}
		return
	case <-time.After(150 * time.Millisecond):
	}
	release()
	if err := <-switched; err != nil {
		t.Error(err)
	}
	if err := <-admitted; err != nil {
		t.Error(err)
	}
	if !sub.IsSubscribed(id) {
		t.Fatal("replacement subscription did not start")
	}
}

func TestAuthorityFenceRejectsMalformedDispatch(t *testing.T) {
	m, profiles, _ := programSubscriptionFixture(t, "agent")
	for _, tc := range []struct{ op, params string }{
		{"take_control", `{"surface_id":"fixture","owner":"human","extra":true}`},
		{"take_control", `{"surface_id":"fixture","owner":"agent"}`},
		{"destroy", `{"surface_id":"fixture","extra":true}`},
		{"view", `{"surface_id":42}`},
		{"login", `{"surface_id":""}`},
	} {
		t.Run(tc.op+"/"+tc.params, func(t *testing.T) {
			h := subscriptionHandler(m, profiles, nil, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
				t.Error("invalid authority request reached dispatch")
				return nil, nil
			})
			e := authorityRequest(tc.op, "fixture")
			e.Body = json.RawMessage(fmt.Sprintf(`{"schema":"surface_request/v0.2","op":%q,"params":%s}`, tc.op, tc.params))
			events, err := h(context.Background(), e)
			if err != nil || len(events) != 1 || !strings.Contains(string(events[0]), `"event":"error"`) {
				t.Fatalf("expected wire refusal, got %s: %v", events, err)
			}
		})
	}
}

func TestAuthorityFenceRetainsCommittedReplyWhenRestartFails(t *testing.T) {
	ctx := context.Background()
	m, profiles, root := programSubscriptionFixture(t, "human")
	id := subscriptionSurface(t, m, "browser", "static-browser")
	sub, err := frames.NewSubscriptions(ctx, frames.SubscriptionConfig{
		MaxSubscriptions: 1, PollInterval: time.Millisecond,
		CaptureTimeout: time.Second, ShutdownTimeout: time.Second,
	}, &programSubscriptionSource{entered: make(chan string, 1)}, &frames.Publisher{}, func(context.Context, json.RawMessage) error { return nil })
	if err != nil {
		t.Fatal(err)
	}
	if err := sub.Subscribe(ctx, id); err != nil {
		t.Fatal(err)
	}
	reply := json.RawMessage(`{"schema":"surface_event/v0.2","event":"state_changed"}`)
	h := subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
		if err := sub.Close(ctx); err != nil {
			return nil, err
		}
		return []json.RawMessage{reply}, nil
	})
	got, err := h(ctx, authorityRequest("SwitchRole", id))
	if err != nil || len(got) != 1 || string(got[0]) != string(reply) {
		t.Fatalf("committed reply was lost after a restart failure: %s: %v", got, err)
	}
}

type authorityTransportPolicy struct {
	lifecyclePolicy
	frameWriting chan struct{}
	releaseWrite chan struct{}
}

func (p *authorityTransportPolicy) ValidateEnvelope(raw []byte) (ipc.Envelope, error) {
	e, err := p.lifecyclePolicy.ValidateEnvelope(raw)
	if err == nil && strings.Contains(string(e.Body), `"event":"frame_ready"`) {
		close(p.frameWriting)
		<-p.releaseWrite
	}
	return e, err
}

func TestAuthorityFenceWaitsForProductionTransport(t *testing.T) {
	for _, op := range []string{"take_control", "view", "login", "SwitchRole"} {
		t.Run(op, func(t *testing.T) {
			m, profiles, root := programSubscriptionFixture(t, "human")
			id := subscriptionSurface(t, m, "browser", "static-browser")
			b, err := m.SubscriptionBinding(id)
			if err != nil {
				t.Fatal(err)
			}
			path, digest := writeTestPNG(t, root)
			if err := os.MkdirAll(b.FramesRoot, 0700); err != nil {
				t.Fatal(err)
			}
			target := filepath.Join(b.FramesRoot, "transport.png")
			if err := os.Rename(path, target); err != nil {
				t.Fatal(err)
			}
			pub, err := frames.NewPublisher(frames.PublishConfig{RAMRoot: root, MaxFrameBytes: 8192, MaxPixels: 2, MaxSurfaces: 1})
			if err != nil {
				t.Fatal(err)
			}
			defer pub.Close()
			source := &delayedAuthorityFrame{binding: b, frame: capsule.NativeFrame{Path: target, Seq: 1, Width: 2, Height: 1, TSNS: 1, SHA256RGB24: digest, Generation: b.Container, Window: &capsule.Window{ID: b.Window, W: 2, H: 1}}}
			cfg := ipc.Config{
				SocketPath: filepath.Join(root, "authority.sock"), UID: uint32(os.Getuid()),
				MaxFrameBytes: 8192, MaxDepth: 32, MaxStringBytes: 4096, MaxKeys: 128,
				MaxArrayItems: 128, MaxReplayEntries: 128, MaxConnections: 1,
				HelloTimeout: 2 * time.Second, ReadTimeout: 5 * time.Second, WriteTimeout: 2 * time.Second,
				ProbeTimeout: time.Second, ShutdownTimeout: 2 * time.Second,
			}
			listener, err := net.ListenUnix("unix", &net.UnixAddr{Name: cfg.SocketPath, Net: "unix"})
			if err != nil {
				t.Fatal(err)
			}
			defer listener.Close()
			if err := listener.SetDeadline(time.Now().Add(2 * time.Second)); err != nil {
				t.Fatal(err)
			}
			reg := ipc.Envelope{
				Schema: "envelope/v0.2", MsgID: "reg", SessionID: "s-1", Seq: 1, Nonce: "registration",
				From: ipc.Endpoint{Component: "core", Instance: "core-1"},
				To:   ipc.Endpoint{Component: "daemon", Instance: "daemon-1"},
				Body: json.RawMessage(`{"schema":"hello/v0.2","component":"daemon"}`),
			}
			ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
			defer cancel()
			policy := &authorityTransportPolicy{frameWriting: make(chan struct{}), releaseWrite: make(chan struct{})}
			release := sync.OnceFunc(func() { close(policy.releaseWrite) })
			defer release()
			dispatch := make(chan struct{})
			done := make(chan error, 1)
			var h ipc.Handler
			var sub *frames.Subscriptions
			go func() {
				streamErr := connectStreaming(ctx, cfg, policy, reg, func(c context.Context, e ipc.Envelope) ([]json.RawMessage, error) {
					if e.MsgID != reg.MsgID {
						return h(c, e)
					}
					session := c.Value(streamKey{}).(streamSession)
					newSub, err := frames.NewSubscriptions(session.ctx, frames.SubscriptionConfig{
						MaxSubscriptions: 1, PollInterval: time.Millisecond,
						CaptureTimeout: 3 * time.Second, ShutdownTimeout: 2 * time.Second,
					}, source, pub, session.emit)
					if err != nil {
						return nil, err
					}
					sub = newSub
					h = subscriptionHandler(m, profiles, map[string]*frames.Subscriptions{root: sub}, func(context.Context, ipc.Envelope) ([]json.RawMessage, error) {
						close(dispatch)
						return []json.RawMessage{json.RawMessage(`{"schema":"surface_event/v0.2","event":"state_changed"}`)}, nil
					})
					return nil, nil
				})
				if sub != nil {
					_ = sub.Close(context.Background())
				}
				done <- streamErr
			}()
			conn, err := listener.AcceptUnix()
			if err != nil {
				t.Fatal(err)
			}
			defer conn.Close()
			framer, err := ipc.NewFramer(conn, cfg)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := framer.Read(ctx); err != nil {
				t.Fatal(err)
			}
			subscribe := reg
			subscribe.MsgID, subscribe.Seq, subscribe.Nonce = "subscribe", 2, "subscribe"
			subscribe.Body = authorityRequest("frame_subscribe", id).Body
			raw, err := json.Marshal(subscribe)
			if err != nil {
				t.Fatal(err)
			}
			if err := framer.Write(ctx, raw); err != nil {
				t.Fatal(err)
			}
			authorityWait(t, policy.frameWriting, "production writer reached its frame")
			arg := id
			if op == "view" || op == "login" {
				arg = b.Container
			}
			request := reg
			request.MsgID, request.Seq, request.Nonce = "authority", 3, "authority"
			request.Body = authorityRequest(op, arg).Body
			request.Schema = ipc.EnvelopeSchema(request.Body)
			raw, err = json.Marshal(request)
			if err != nil {
				t.Fatal(err)
			}
			if err := framer.Write(ctx, raw); err != nil {
				t.Fatal(err)
			}
			select {
			case <-dispatch:
				t.Error("authority dispatch overtook a frame in the production writer")
			case <-time.After(150 * time.Millisecond):
			}
			release()
			for _, event := range []string{"frame_ready", "state_changed"} {
				raw, err := framer.Read(ctx)
				if err != nil || !strings.Contains(string(raw), `"event":"`+event+`"`) {
					t.Fatalf("expected %s in wire order, received %s: %v", event, raw, err)
				}
			}
			authorityWait(t, dispatch, "authority dispatch")
			if err := conn.CloseWrite(); err != nil {
				t.Fatal(err)
			}
			if err := <-done; err != nil && !errors.Is(err, io.EOF) {
				t.Fatal(err)
			}
		})
	}
}
