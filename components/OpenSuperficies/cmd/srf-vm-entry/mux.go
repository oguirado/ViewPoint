package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"opensuperficies.local/srf/src/vmsurface/helpers"
	"opensuperficies.local/srf/src/vmsurface/proto"
	"sync"
	"sync/atomic"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
)

const streamQueueBytes = 16 << 20

type stream struct {
	id       uint32
	frames   chan proto.Frame
	done     chan struct{}
	once     sync.Once
	terminal atomic.Int32
	queued   atomic.Int64
	space    chan struct{}
	deadline time.Time
}

func (s *stream) close() { s.once.Do(func() { close(s.done) }) }

func (s *stream) consumed(n int) {
	s.queued.Add(-int64(n))
	select {
	case s.space <- struct{}{}:
	default:
	}
}

// enqueue retains at most streamQueueBytes of payload, including the frame
// being written downstream. ReadFrame owns at most one additional frame.
// A blocked stream delays other streams on this port, preserving frame order.
func (s *stream) enqueue(f proto.Frame) {
	select {
	case <-s.done:
		return
	default:
	}
	n := int64(len(f.Payload))
	// The common path needs neither a timer nor a wake-up round trip.
	if s.queued.Load()+n <= streamQueueBytes {
		s.queued.Add(n)
		select {
		case s.frames <- f:
			return
		default:
			s.queued.Add(-n)
		}
	}
	until := time.Now().Add(2 * time.Second)
	if !s.deadline.IsZero() {
		until = s.deadline
	}
	timer := time.NewTimer(time.Until(until))
	defer timer.Stop()
	for s.queued.Load()+n > streamQueueBytes {
		select {
		case <-s.space:
		case <-s.done:
			return
		case <-timer.C:
			s.terminal.Store(6)
			s.close()
			return
		}
	}
	s.queued.Add(n)
	// Bound frame descriptors too, so tiny/empty frames cannot grow metadata
	// without limit. Slot pressure uses the same deadline, never drops frames.
	select {
	case <-s.done:
		s.queued.Add(-n)
	case s.frames <- f:
	case <-timer.C:
		s.queued.Add(-n)
		s.terminal.Store(6)
		s.close()
	}
}

type guestInputDelivery struct {
	reserve func() error
	commit  func() error
}

type guestHandoffGateFunc func(ctx context.Context, o proto.Open, delivery guestInputDelivery) (func(delivered bool), error)

type hub struct {
	conn        net.Conn
	writeMu     sync.Mutex
	mu          sync.Mutex
	streams     map[uint32]*stream
	next        uint32
	limit       int
	done        chan struct{}
	once        sync.Once
	handoffGate guestHandoffGateFunc
}

func newHub(c net.Conn, limit int) *hub {
	return newGatedHub(c, limit, nil)
}

func newGatedHub(c net.Conn, limit int, gate guestHandoffGateFunc) *hub {
	h := &hub{conn: c, streams: map[uint32]*stream{}, limit: limit, done: make(chan struct{}), handoffGate: gate}
	go h.read()
	return h
}
func (h *hub) close() {
	h.once.Do(func() {
		close(h.done)
		h.conn.Close()
		h.mu.Lock()
		defer h.mu.Unlock()
		for _, s := range h.streams {
			s.close()
		}
	})
}
func (h *hub) open() (*stream, error) { return h.openContext(context.Background()) }

func (h *hub) openContext(ctx context.Context) (*stream, error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	select {
	case <-h.done:
		return nil, refused(6, "dead peer")
	default:
	}
	if len(h.streams) >= h.limit {
		return nil, refused(7, "stream limit")
	}
	for i := 0; i <= h.limit; i++ {
		h.next++
		if h.next == 0 {
			h.next++
		}
		if h.streams[h.next] == nil {
			deadline, _ := ctx.Deadline()
			s := &stream{id: h.next, frames: make(chan proto.Frame, 1024), done: make(chan struct{}), space: make(chan struct{}, 1), deadline: deadline}
			h.streams[s.id] = s
			return s, nil
		}
	}
	return nil, refused(7, "stream ids exhausted")
}
func (h *hub) remove(s *stream) { h.mu.Lock(); delete(h.streams, s.id); h.mu.Unlock(); s.close() }
func (h *hub) sendLocked(f proto.Frame) error {
	_ = h.conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
	select {
	case <-h.done:
		return io.ErrClosedPipe
	default:
	}
	e := proto.WriteFrame(h.conn, f)
	if e != nil {
		h.close()
	}
	return e
}
func (h *hub) send(f proto.Frame) error {
	h.writeMu.Lock()
	defer h.writeMu.Unlock()
	return h.sendLocked(f)
}

// stageInput reserves a whole command at the guest and prepares its commit
// header before the slot fence is acquired. Only the one-byte decision remains
// on the transport when the fence's owner decides whether to admit the input.
func (h *hub) stageInput(ctx context.Context, s *stream, input proto.StagedInput) (guestInputDelivery, func()) {
	var raw syscall.RawConn
	var staged, prepared, committed bool
	reserve := func() error {
		conn, ok := h.conn.(syscall.Conn)
		if !ok {
			return refused(6, "guest commit transport unavailable")
		}
		var err error
		raw, err = conn.SyscallConn()
		if err != nil {
			return err
		}
		payload, err := json.Marshal(input)
		if err != nil || len(payload) > proto.MaxPayload {
			return refused(5, "invalid staged input")
		}
		if err = h.send(proto.Frame{Type: proto.TInputStage, Stream: s.id, Payload: payload}); err != nil {
			return err
		}
		staged = true
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-s.done:
			return io.ErrClosedPipe
		case ready := <-s.frames:
			s.consumed(len(ready.Payload))
			if ready.Type != proto.TInputReady || len(ready.Payload) != 0 {
				staged = false
				return refused(6, "guest did not reserve staged input")
			}
		}
		h.writeMu.Lock()
		if ctx.Err() != nil {
			h.writeMu.Unlock()
			return ctx.Err()
		}
		_ = h.conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
		if err = proto.WriteInputCommitHeader(h.conn, s.id); err != nil {
			h.close()
			h.writeMu.Unlock()
			return err
		}
		prepared = true
		return nil
	}
	commit := func() error {
		var writeErr error
		err := raw.Control(func(fd uintptr) {
			var n int
			n, writeErr = unix.SendmsgN(int(fd), []byte{1}, nil, nil, unix.MSG_DONTWAIT|unix.MSG_NOSIGNAL)
			if writeErr == nil && n != 1 {
				writeErr = io.ErrShortWrite
			}
		})
		if err != nil {
			return err
		}
		committed = writeErr == nil
		return writeErr
	}
	release := func() {
		if prepared {
			defer h.writeMu.Unlock()
			if !committed {
				_ = h.conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
				if n, err := h.conn.Write([]byte{0}); err != nil || n != 1 {
					h.close()
				}
			}
		} else if staged {
			_ = h.send(proto.Frame{Type: proto.TCancel, Stream: s.id})
		}
	}
	return guestInputDelivery{reserve: reserve, commit: commit}, release
}

func (h *hub) read() {
	defer h.close()
	for {
		f, e := proto.ReadFrame(h.conn)
		if e != nil {
			var p *proto.Error
			if errors.As(e, &p) && p.Code == 5 {
				h.mu.Lock()
				for _, s := range h.streams {
					s.terminal.Store(5)
				}
				h.mu.Unlock()
			}
			return
		}
		h.mu.Lock()
		s := h.streams[f.Stream]
		h.mu.Unlock()
		if s != nil {
			s.enqueue(f)
		}
	}
}

// relayOne preserves the client's local stream id while allocating a unique guest id.
func relayOne(ctx context.Context, c net.Conn, h *hub) {
	defer c.Close()
	_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
	_ = c.SetReadDeadline(time.Now().Add(5 * time.Second))
	f, e := proto.ReadFrame(c)
	if e != nil || f.Type != proto.TOpen || f.Stream == 0 {
		_ = proto.WriteFrame(c, proto.Frame{Type: proto.TExit, Stream: f.Stream, Payload: []byte(`{"rc":5}`)})
		return
	}
	var o proto.Open
	if json.Unmarshal(f.Payload, &o) != nil {
		_ = proto.WriteFrame(c, proto.Frame{Type: proto.TExit, Stream: f.Stream, Payload: []byte(`{"rc":5}`)})
		return
	}
	deadline, err := proto.Allowed(o, helpers.Hashes())
	if err != nil {
		writeExit(c, f.Stream, 2)
		return
	}
	stdinLimit, err := proto.StdinLimit(o, helpers.Hashes())
	if err != nil {
		writeExit(c, f.Stream, 2)
		return
	}
	if deadline > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, time.Duration(deadline)*time.Millisecond)
		defer cancel()
	}
	bound := newStdoutBound(o)
	local := f.Stream
	_, mutKind := isPrimaryMutatingGuestInput(o)
	bufferedMutating := h.handoffGate != nil && mutKind != "" && stdinLimit >= 0

	var bufferedStdin []byte
	if bufferedMutating {
		_ = c.SetReadDeadline(time.Now().Add(5 * time.Second))
		var totalStdin int64
		for {
			inF, inErr := proto.ReadFrame(c)
			if inErr != nil {
				rc := 6
				var p *proto.Error
				if errors.As(inErr, &p) && p.Code == 5 {
					rc = 5
				}
				writeExit(c, local, rc)
				return
			}
			if inF.Stream != local || (inF.Type != proto.TStdin && inF.Type != proto.TStdinEOF && inF.Type != proto.TCancel) {
				writeExit(c, local, 5)
				return
			}
			if inF.Type == proto.TCancel {
				writeExit(c, local, 6)
				return
			}
			if inF.Type == proto.TStdin {
				totalStdin += int64(len(inF.Payload))
				if totalStdin > stdinLimit {
					writeExit(c, local, 5)
					return
				}
				bufferedStdin = append(bufferedStdin, inF.Payload...)
			}
			if inF.Type == proto.TStdinEOF {
				if len(inF.Payload) != 0 {
					writeExit(c, local, 5)
					return
				}
				break
			}
		}
	}

	_ = c.SetReadDeadline(time.Time{})
	s, e := h.openContext(ctx)
	if e != nil {
		_ = proto.WriteFrame(c, proto.Frame{Type: proto.TExit, Stream: local, Payload: []byte(`{"rc":7}`)})
		return
	}
	defer h.remove(s)
	sentToGuest := false
	defer func() {
		if sentToGuest {
			_ = h.send(proto.Frame{Type: proto.TCancel, Stream: s.id})
		}
	}()
	f.Stream = s.id

	var onGuestDone func(bool)
	defer func() {
		if onGuestDone != nil {
			onGuestDone(false)
			onGuestDone = nil
		}
	}()

	if h.handoffGate != nil && mutKind != "" {
		delivery, release := h.stageInput(ctx, s, proto.StagedInput{Open: o, Stdin: bufferedStdin})
		doneFn, gateErr := h.handoffGate(ctx, o, delivery)
		release()
		if gateErr != nil {
			writeExit(c, local, 6)
			return
		}
		sentToGuest = true
		onGuestDone = doneFn
	} else {
		if h.send(f) != nil {
			return
		}
		sentToGuest = true
	}

	upstream := make(chan int, 1)
	go func() {
		rc := 6
		defer func() { upstream <- rc }()
		for {
			uf, ue := proto.ReadFrame(c)
			if ue != nil {
				if bufferedMutating && errors.Is(ue, io.EOF) {
					return
				}
				var p *proto.Error
				if errors.As(ue, &p) && p.Code == 5 {
					rc = 5
				}
				return
			}
			if bufferedMutating {
				if uf.Stream != local || uf.Type != proto.TCancel {
					rc = 5
					return
				}
				uf.Stream = s.id
				_ = h.send(uf)
				return
			}
			if uf.Stream != local || (uf.Type != proto.TStdin && uf.Type != proto.TStdinEOF && uf.Type != proto.TCancel) {
				rc = 5
				return
			}
			uf.Stream = s.id
			if h.send(uf) != nil {
				return
			}
			if uf.Type == proto.TCancel {
				return
			}
		}
	}()
	for {
		select {
		case f := <-s.frames:
			if f.Type != proto.TStdout && f.Type != proto.TStderr && f.Type != proto.TExit {
				writeExit(c, local, 5)
				return
			}
			if f.Type == proto.TStdout && !bound.accept(f.Payload) {
				writeExit(c, local, 5)
				return
			}
			var exitRC int
			if f.Type == proto.TExit {
				var x proto.Exit
				if json.Unmarshal(f.Payload, &x) != nil || x.RC < 0 || x.RC > 255 || x.RC == 1 || (x.RC == 0 && !bound.complete()) {
					writeExit(c, local, 5)
					return
				}
				exitRC = x.RC
				if onGuestDone != nil {
					onGuestDone(exitRC == 0)
					onGuestDone = nil
				}
			}
			f.Stream = local
			_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
			if proto.WriteFrame(c, f) != nil {
				return
			}
			s.consumed(len(f.Payload))
			if f.Type == proto.TExit {
				return
			}
		case rc := <-upstream:
			if bufferedMutating && rc == 6 {
				// Client closed read-side EOF after sending TStdinEOF; continue waiting for guest TExit unless cancelled.
				upstream = nil
				continue
			}
			writeExit(c, local, rc)
			return
		case <-s.done:
			rc := int(s.terminal.Load())
			if rc == 0 {
				rc = 6
			}
			writeExit(c, local, rc)
			return
		case <-ctx.Done():
			rc := int(s.terminal.Load())
			if rc == 0 {
				rc = 6
			}
			writeExit(c, local, rc)
			return
		}
	}
}
func relayView(ctx context.Context, c net.Conn, h *hub) {
	defer c.Close()
	s, e := h.openContext(ctx)
	if e != nil {
		return
	}
	defer h.remove(s)
	defer h.send(proto.Frame{Type: proto.TViewClose, Stream: s.id})
	if h.send(proto.Frame{Type: proto.TViewOpen, Stream: s.id}) != nil {
		return
	}
	upstream := make(chan struct{})
	go func() {
		defer close(upstream)
		buf := make([]byte, 32*1024)
		for {
			n, e := c.Read(buf)
			if n > 0 {
				if h.send(proto.Frame{Type: proto.TViewData, Stream: s.id, Payload: buf[:n]}) != nil {
					return
				}
			}
			if e != nil {
				return
			}
		}
	}()
	for {
		select {
		case f := <-s.frames:
			if f.Type == proto.TViewClose {
				return
			}
			if f.Type != proto.TViewData {
				return
			}
			_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
			if _, e = c.Write(f.Payload); e != nil {
				return
			}
			s.consumed(len(f.Payload))
		case <-upstream:
			return
		case <-s.done:
			return
		case <-ctx.Done():
			return
		}
	}
}

func client(ctx context.Context, c net.Conn, o proto.Open, in io.ReadCloser, out, errout io.Writer) int {
	if deadline, err := proto.Allowed(o, helpers.Hashes()); err == nil && deadline > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, time.Duration(deadline)*time.Millisecond)
		defer cancel()
	}
	defer c.Close()
	defer in.Close()
	payload, e := json.Marshal(o)
	if e != nil {
		return 5
	}
	var mu sync.Mutex
	send := func(f proto.Frame) error {
		mu.Lock()
		defer mu.Unlock()
		_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
		return proto.WriteFrame(c, f)
	}
	if send(proto.Frame{Type: proto.TOpen, Stream: 1, Payload: payload}) != nil {
		return 6
	}
	done := make(chan struct{})
	defer close(done)
	go func() {
		select {
		case <-ctx.Done():
			_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
			c.Close()
		case <-done:
		}
	}()
	go func() {
		hadInput := false
		buf := make([]byte, 32*1024)
		for {
			n, e := in.Read(buf)
			if n > 0 {
				hadInput = true
				if send(proto.Frame{Type: proto.TStdin, Stream: 1, Payload: buf[:n]}) != nil {
					return
				}
			}
			if e != nil {
				if e == io.EOF {
					// docker exec starts the recorder without -i; its initial
					// stdin EOF is not a request to terminate the event stream.
					// Signals and loss of the shim connection still CANCEL it.
					if o.StdinCap != -1 || hadInput {
						_ = send(proto.Frame{Type: proto.TStdinEOF, Stream: 1})
					}
				} else {
					_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
					c.Close()
				}
				return
			}
		}
	}()
	bound := newStdoutBound(o)
	var tail []byte
	defer func() { _, _ = errout.Write(tail) }()
	for {
		f, e := proto.ReadFrame(c)
		if e != nil {
			if ctx.Err() != nil {
				return 6
			}
			var p *proto.Error
			if errors.As(e, &p) && p.Code == 5 {
				_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
				return 5
			}
			return 6
		}
		if f.Stream != 1 {
			return 5
		}
		switch f.Type {
		case proto.TStdout:
			if !bound.accept(f.Payload) {
				_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
				return 5
			}
			if _, e = out.Write(f.Payload); e != nil {
				_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
				return 6
			}
		case proto.TStderr:
			tail = append(tail, f.Payload...)
			if len(tail) > 4096 {
				tail = tail[len(tail)-4096:]
			}
		case proto.TExit:
			var x proto.Exit
			if json.Unmarshal(f.Payload, &x) != nil || x.RC < 0 || x.RC > 255 || x.RC == 1 {
				return 5
			}
			if x.RC == 0 && !bound.complete() {
				_ = send(proto.Frame{Type: proto.TCancel, Stream: 1})
				return 5
			}
			return x.RC
		default:
			return 5
		}
	}
}

func writeExit(c net.Conn, id uint32, rc int) {
	_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
	p, _ := json.Marshal(proto.Exit{RC: rc})
	_ = proto.WriteFrame(c, proto.Frame{Type: proto.TExit, Stream: id, Payload: p})
}
