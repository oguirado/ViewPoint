// Package measurement writes native daemon-adapter rows for an opt-in run.
package measurement

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"sync"
)

const component = "daemon-adapter"
const queueSize = 128

type Operation uint8

const (
	SurfaceList Operation = iota
	SurfaceInput
	operationCount
)

var operationNames = [operationCount]string{"surface.list", "surface.input"}

type Censor string

const (
	Timeout Censor = "timeout"
	Drop    Censor = "drop"
)

type observation struct {
	op       Operation
	stamp    uint64
	duration uint64
	proposal string
	reason   Censor
}

type loss struct {
	backpressure uint64
	timeout      uint64
	drop         uint64
}

func (l *loss) failed(reason Censor) {
	l.drop++
	if reason == Timeout {
		l.timeout++
	}
}

type appendFile interface {
	io.WriteCloser
	Sync() error
}

type Recorder struct {
	clock func() uint64
	queue chan observation
	done  chan struct{}

	mu     sync.Mutex
	closed bool
	active [operationCount]uint64
	losses [operationCount]loss
	ok     bool

	// The opening append hands these fields to the single draining goroutine.
	file     appendFile
	common   map[string]any
	seq      uint64
	lastTime uint64
	partial  bool
	writeErr error
	closeErr error
}

func Open(dir, build string, argv []string, config any, clock func() uint64) (*Recorder, error) {
	metadata, err := runMetadata(build)
	if err != nil {
		return nil, err
	}
	argvHash, err := fingerprint(argv)
	if err != nil {
		return nil, err
	}
	configHash, err := fingerprint(config)
	if err != nil {
		return nil, err
	}
	file, err := openStream(dir, metadata["run_id"].(string))
	if err != nil {
		return nil, err
	}
	return start(file, metadata, argvHash, configHash, clock)
}

func start(file appendFile, common map[string]any, argvHash, configHash string, clock func() uint64) (*Recorder, error) {
	r := &Recorder{clock: clock, queue: make(chan observation, queueSize), done: make(chan struct{}), file: file, common: common}
	if !r.append("run_open", r.clock(), map[string]any{"argv_sha256": argvHash, "config_sha256": configHash}) {
		return nil, errors.Join(r.writeErr, file.Sync(), file.Close())
	}
	go r.drain()
	return r, nil
}

func (r *Recorder) Begin(op Operation) uint64 {
	if op >= operationCount {
		return 0
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.closed {
		return 0
	}
	stamp := r.clock()
	if stamp == 0 {
		r.losses[op].drop++
		return 0
	}
	r.active[op]++
	return stamp
}

func (r *Recorder) Finish(op Operation, started uint64, proposal string, reason Censor) {
	if started == 0 || op >= operationCount {
		return
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.closed || r.active[op] == 0 {
		return
	}
	r.active[op]--
	switch reason {
	case "", Timeout, Drop, "backpressure":
	default:
		reason = Drop
	}
	finished := r.clock()
	if finished < started {
		r.losses[op].failed(reason)
		return
	}
	if op != SurfaceInput || len(proposal) > 128 || !publicString(proposal) {
		proposal = ""
	}
	select {
	case r.queue <- observation{op, finished, finished - started, proposal, reason}:
	default:
		r.losses[op].backpressure++
		r.losses[op].failed(reason)
	}
}

// Close drains admitted observations, records incomplete operations, then
// syncs and closes the stream. Subsequent callers see the same result.
func (r *Recorder) Close(ok bool) error {
	r.mu.Lock()
	if !r.closed {
		r.closed = true
		r.ok = ok
		for op, count := range r.active {
			r.losses[op].drop += count
		}
		close(r.queue)
	}
	r.mu.Unlock()
	<-r.done
	return r.closeErr
}

func (r *Recorder) drain() {
	var writeLoss [operationCount]loss
	for event := range r.queue {
		fields := map[string]any{"name": operationNames[event.op]}
		if event.proposal != "" {
			fields["corr"] = map[string]string{"proposal_id": event.proposal}
		}
		kind := "span"
		if event.reason == "" {
			fields["dur_ns"] = event.duration
		} else {
			kind = "censored"
			fields["reason"] = event.reason
		}
		if !r.append(kind, event.stamp, fields) {
			writeLoss[event.op].failed(event.reason)
		}
	}
	// Reading the closed channel synchronizes the final loss and status snapshot.
	canClose := !r.partial
	for op, lost := range r.losses {
		name := operationNames[op]
		canClose = canClose && r.appendLoss(name, "backpressure", lost.backpressure)
		canClose = canClose && r.appendLoss(name, "timeout", lost.timeout+writeLoss[op].timeout)
		canClose = canClose && r.appendLoss(name, "drop", lost.drop+writeLoss[op].drop)
	}
	if canClose {
		status := "error"
		if r.ok && r.writeErr == nil {
			status = "ok"
		}
		r.append("run_close", r.clock(), map[string]any{"rows": r.seq + 1, "status": status})
	}
	r.closeErr = errors.Join(r.writeErr, r.file.Sync(), r.file.Close())
	close(r.done)
}

func (r *Recorder) appendLoss(name, reason string, count uint64) bool {
	return count == 0 || (r.append("censored", r.clock(), map[string]any{"name": name, "reason": reason}) &&
		r.append("counter", r.clock(), map[string]any{"name": name + "." + reason, "value": count}))
}

func (r *Recorder) append(kind string, now uint64, fields map[string]any) bool {
	if r.partial {
		return false
	}
	if now == 0 || now < r.lastTime {
		r.writeErr = errors.New("measurement monotonic clock unavailable")
		return false
	}
	for k, v := range r.common {
		fields[k] = v
	}
	fields["kind"], fields["seq"], fields["t_mono_ns"] = kind, r.seq, now
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(fields); err != nil {
		r.writeErr = err
		return false
	}
	data := unescapeLineSeparators(buf.Bytes())
	n, err := r.file.Write(data)
	if n == len(data) {
		r.seq++
		r.lastTime = now
		if err != nil {
			r.writeErr = err
		}
		return true
	}
	if err == nil {
		err = io.ErrShortWrite
	}
	r.writeErr = err
	r.partial = n > 0 // An incomplete line cannot be repaired in an append-only stream.
	return false
}

// Go's JSON encoder escapes these two Unicode characters for JavaScript.
// The sink requires literal UTF-8. Skip escaped backslashes and quotes.
func unescapeLineSeparators(line []byte) []byte {
	if !bytes.Contains(line, []byte(`\u202`)) {
		return line
	}
	out := line[:0]
	for i := 0; i < len(line); i++ {
		if line[i] != '\\' || i+1 == len(line) {
			out = append(out, line[i])
			continue
		}
		if len(line)-i >= 6 && string(line[i+1:i+5]) == "u202" && (line[i+5] == '8' || line[i+5] == '9') {
			out = append(out, 0xe2, 0x80, 0xa8+(line[i+5]-'8'))
			i += 5
			continue
		}
		out = append(out, line[i], line[i+1])
		i++
	}
	return out
}
