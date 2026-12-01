package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"

	"golang.org/x/sys/unix"
)

type captureClock struct {
	Domain    string `json:"clock_domain"`
	Boot      string `json:"boot_id"`
	Namespace string `json:"time_namespace_id"`
}

func readCaptureClock() (captureClock, error) {
	boot, err := os.ReadFile("/proc/sys/kernel/random/boot_id")
	if err != nil {
		return captureClock{}, err
	}
	ns, err := os.Readlink("/proc/self/ns/time")
	if err != nil {
		return captureClock{}, err
	}
	clock := captureClock{"CLOCK_MONOTONIC", strings.TrimSpace(string(boot)), ns}
	if clock.Boot == "" || clock.Namespace == "" {
		return captureClock{}, errors.New("missing host clock identity")
	}
	return clock, nil
}

type nativeStamps struct {
	file   *os.File
	prefix string
}

func openNativeStamps(path string) (*nativeStamps, error) {
	if path == "" {
		return nil, nil
	}
	if !filepath.IsAbs(path) {
		return nil, errors.New("MV_OBS_STAGES_PATH must be absolute")
	}
	var random [16]byte
	if _, err := rand.Read(random[:]); err != nil {
		return nil, err
	}
	fd, err := unix.Open(path, unix.O_WRONLY|unix.O_APPEND|unix.O_CREAT|unix.O_CLOEXEC|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0600)
	if err != nil {
		return nil, err
	}
	var st unix.Stat_t
	if unix.Fstat(fd, &st) != nil || st.Mode&unix.S_IFMT != unix.S_IFREG || st.Mode&077 != 0 || st.Nlink != 1 || st.Uid != uint32(os.Geteuid()) {
		_ = unix.Close(fd)
		return nil, errors.New("MV_OBS_STAGES_PATH must be a private regular file")
	}
	return &nativeStamps{file: os.NewFile(uintptr(fd), path), prefix: "srf:" + hex.EncodeToString(random[:])}, nil
}

type nativePoint struct {
	stage string
	mono  uint64
}

type nativeTrace struct {
	mono   func() uint64
	points [6]nativePoint
	n      int
}

func (t *nativeTrace) mark(stage string) {
	if t != nil {
		t.points[t.n] = nativePoint{stage, t.mono()}
		t.n++
	}
}

type nativeRow struct {
	Stage string `json:"stage"`
	Mono  uint64 `json:"monotonic_ns"`
	captureClock
	JoinID     string `json:"join_id"`
	RequestID  string `json:"request_id"`
	Role       string `json:"role"`
	PID        int    `json:"pid"`
	Generation string `json:"generation"`
	CaptureSeq uint64 `json:"capture_seq"`
	Branch     string `json:"capture_branch"`
	Outcome    string `json:"outcome,omitempty"`
	Reason     string `json:"reason,omitempty"`
}

func (s *nativeStamps) append(trace *nativeTrace, req serveRequest, reply *serveReply) error {
	if trace.n == 0 {
		return nil
	}
	var batch bytes.Buffer
	encoder := json.NewEncoder(&batch)
	row := nativeRow{
		captureClock: reply.captureClock, JoinID: reply.JoinID, RequestID: req.ID,
		Role: "native", PID: os.Getpid(), Generation: reply.Generation,
		CaptureSeq: reply.Seq, Branch: "native",
	}
	last := reply.StartNS
	for i, point := range trace.points[:trace.n] {
		if point.mono <= last || point.mono >= reply.EndNS {
			return errors.New("native stage clock did not increase within capture")
		}
		row.Stage, row.Mono = point.stage, point.mono
		if i == trace.n-1 {
			row.Outcome, row.Reason = "ok", reply.Error
			if reply.Error != "" {
				row.Outcome = "error"
			}
		}
		if err := encoder.Encode(row); err != nil {
			return err
		}
		last = point.mono
	}
	n, err := s.file.Write(batch.Bytes())
	if err == nil && n != batch.Len() {
		return io.ErrShortWrite
	}
	return err
}
