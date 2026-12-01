package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/png"
	"io"
	"net"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
	"opensuperficies.local/srf/src/ramcap"
)

const (
	serveSocket    = "capture.sock"
	requestLimit   = 1024
	requestTimeout = time.Second
	replyTimeout   = 2 * time.Second
)

type serveRequest struct {
	ID         string
	Generation string
	PNG        bool
}

type serveReply struct {
	ID         string `json:"request_id"`
	Generation string `json:"generation"`
	captureClock
	JoinID    string `json:"join_id,omitempty"`
	Seq       uint64 `json:"capture_seq,omitempty"`
	StartNS   uint64 `json:"start_ns"`
	EndNS     uint64 `json:"end_ns"`
	PairBytes int64  `json:"pair_bytes"`
	PNGBytes  int    `json:"png_bytes"`
	Error     string `json:"error,omitempty"`
}

type residentImageServer interface {
	imageServer
	geometry(uint32) (imageGeometry, error)
	imageAt(imageGeometry) ([]byte, error)
	idle() error
}

type residentCapturer struct {
	d          dependencies
	xid        uint32
	generation string
	clock      captureClock
	stamps     *nativeStamps
	server     residentImageServer
	seq        uint64
}

func runServe(args []string, stderr io.Writer, d dependencies) int {
	const usage = "usage: serve :100 <u32> <absolute-private-capsule-dir> <generation>"
	if len(args) != 4 || !filepath.IsAbs(args[2]) || !validServeID(args[3]) || d.stdin == nil {
		fmt.Fprintln(stderr, usage)
		return 2
	}
	pair, err := parseArgs([]string{"pair", args[0], args[1]})
	if err != nil {
		fmt.Fprintln(stderr, usage)
		return 2
	}
	signals, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM)
	defer stop()
	ctx, cancel := context.WithCancel(signals)
	defer cancel()
	go func() {
		// stdin is the supervisor's lifetime pipe.
		_, _ = io.Copy(io.Discard, d.stdin)
		cancel()
	}()
	if err := serve(ctx, args[2], args[3], pair.xid, os.Getenv("MV_OBS_STAGES_PATH"), d); err != nil {
		fmt.Fprintln(stderr, "E_SERVE:", err)
		return 5
	}
	return 0
}

func serve(ctx context.Context, dir, generation string, xid uint32, stampPath string, d dependencies) error {
	clock, err := readCaptureClock()
	if err != nil {
		return err
	}
	if d.mono == nil {
		d.mono = monoNow
	}
	// Hold the flock on the directory inode itself. Aliases of the same
	// directory contend, and there is no lock file to race with removal.
	dirFD, err := lockCapsuleDir(dir)
	if err != nil {
		return err
	}
	defer unix.Close(dirFD)
	if d.lockScope != nil {
		scopeFD, err := d.lockScope()
		if err != nil {
			return err
		}
		defer unix.Close(scopeFD)
	}
	stamps, err := openNativeStamps(stampPath)
	if err != nil {
		return err
	}
	if stamps != nil {
		defer stamps.file.Close()
	}
	socket := filepath.Join("/proc/self/fd", strconv.Itoa(dirFD), serveSocket)
	ln, err := listenCaptureSocket(socket)
	if err != nil {
		return err
	}
	defer os.Remove(socket)
	defer ln.Close()

	s := residentCapturer{d: d, xid: xid, generation: generation, clock: clock, stamps: stamps}
	defer s.disconnect()
	stop := context.AfterFunc(ctx, func() { _ = ln.Close() })
	defer stop()
	for ctx.Err() == nil {
		conn, err := ln.AcceptUnix()
		if err != nil {
			if ctx.Err() != nil {
				return nil
			}
			return err
		}
		s.handle(ctx, conn)
	}
	return nil
}

func lockCapsuleDir(dir string) (int, error) {
	path := filepath.Join(dir, serveSocket)
	if !filepath.IsAbs(dir) || len(path) >= len(unix.RawSockaddrUnix{}.Path) {
		return -1, errors.New("invalid capsule socket path")
	}
	fd, err := unix.Open(filepath.Clean(dir), unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return -1, err
	}
	var st unix.Stat_t
	if err = unix.Fstat(fd, &st); err == nil {
		if st.Uid != uint32(os.Geteuid()) || st.Mode&07777 != 0700 {
			err = errors.New("capsule directory must be owned by the server and mode 0700")
		} else {
			err = flockCapture(fd)
		}
	}
	if err != nil {
		_ = unix.Close(fd)
		return -1, err
	}
	return fd, nil
}

// The fixed framebuffer mount identifies the capture scope independently of
// the client-facing directory supplied by the supervisor.
func lockFramebufferScope() (int, error) {
	fd, err := unix.Open(filepath.Dir(fbPath), unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW|unix.O_CLOEXEC, 0)
	if err != nil {
		return -1, err
	}
	var fs unix.Statfs_t
	if err = unix.Fstatfs(fd, &fs); err == nil {
		if int64(fs.Type) != unix.TMPFS_MAGIC {
			err = errors.New("capsule framebuffer directory must be tmpfs")
		} else {
			err = flockCapture(fd)
		}
	}
	if err != nil {
		_ = unix.Close(fd)
		return -1, err
	}
	return fd, nil
}

func flockCapture(fd int) error {
	err := unix.Flock(fd, unix.LOCK_EX|unix.LOCK_NB)
	if errors.Is(err, unix.EWOULDBLOCK) {
		return errors.New("capsule already has a capture holder")
	}
	return err
}

func listenCaptureSocket(path string) (*net.UnixListener, error) {
	if info, err := os.Lstat(path); err == nil {
		if info.Mode()&os.ModeSocket == 0 {
			return nil, errors.New("capture socket path is occupied")
		}
		conn, err := net.DialTimeout("unix", path, requestTimeout)
		if err == nil {
			_ = conn.Close()
			return nil, errors.New("capture socket already has a listener")
		}
		if !errors.Is(err, unix.ECONNREFUSED) {
			return nil, err
		}
		if err := os.Remove(path); err != nil {
			return nil, err
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return nil, err
	}

	ln, err := net.ListenUnix("unix", &net.UnixAddr{Name: path, Net: "unix"})
	if err != nil {
		return nil, err
	}
	ln.SetUnlinkOnClose(false)
	if err = os.Chmod(path, 0600); err != nil {
		_ = ln.Close()
		_ = os.Remove(path)
		return nil, err
	}
	return ln, nil
}

func validServeID(id string) bool {
	if len(id) == 0 || len(id) > 128 {
		return false
	}
	for i := range len(id) {
		c := id[i]
		if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' ||
			c == '-' || c == '_' || c == '.' || c == ':') {
			return false
		}
	}
	return true
}

func parseServeRequest(line []byte) (serveRequest, bool) {
	var req serveRequest
	dec := json.NewDecoder(bytes.NewReader(line))
	if tok, err := dec.Token(); err != nil || tok != json.Delim('{') {
		return req, false
	}
	var id, generation *string
	var wantPNG *bool
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return req, false
		}
		switch tok {
		case "request_id":
			if id != nil || dec.Decode(&id) != nil || id == nil || !validServeID(*id) {
				return req, false
			}
			req.ID = *id
		case "generation":
			if generation != nil || dec.Decode(&generation) != nil || generation == nil || !validServeID(*generation) {
				return req, false
			}
			req.Generation = *generation
		case "png":
			if wantPNG != nil || dec.Decode(&wantPNG) != nil || wantPNG == nil {
				return req, false
			}
			req.PNG = *wantPNG
		default:
			return req, false
		}
	}
	if tok, err := dec.Token(); err != nil || tok != json.Delim('}') {
		return req, false
	}
	_, err := dec.Token()
	return req, err == io.EOF && id != nil && generation != nil
}

func (s *residentCapturer) handle(ctx context.Context, conn *net.UnixConn) {
	defer conn.Close()
	stop := context.AfterFunc(ctx, func() { _ = conn.Close() })
	defer stop()
	if conn.SetReadDeadline(time.Now().Add(requestTimeout)) != nil {
		return
	}
	line, err := bufio.NewReaderSize(conn, requestLimit).ReadSlice('\n')
	if err != nil {
		return
	}
	req, valid := parseServeRequest(line)
	reply := serveReply{ID: req.ID, Generation: s.generation, captureClock: s.clock}
	var a, b, pngData []byte
	switch {
	case !valid:
		reply.Error = "bad_request"
	case req.Generation != s.generation:
		reply.Error = "stale_generation"
	case ctx.Err() != nil:
		return
	default:
		a, b, pngData = s.capture(req, &reply)
	}
	if conn.SetWriteDeadline(time.Now().Add(replyTimeout)) != nil {
		return
	}
	if json.NewEncoder(conn).Encode(reply) != nil || reply.Error != "" {
		return
	}
	if writePair(conn, a, b) == nil && len(pngData) != 0 {
		_, _ = conn.Write(pngData)
	}
}

func (s *residentCapturer) disconnect() {
	if s.server != nil {
		s.server.Close()
		s.server = nil
	}
}

func (s *residentCapturer) connect() error {
	if s.server == nil {
		server, err := s.d.open()
		if err != nil {
			return err
		}
		resident, ok := server.(residentImageServer)
		if !ok {
			server.Close()
			return errors.New("X server does not support resident geometry")
		}
		s.server = resident
	}
	return renewDeadline(s.server)
}

func (s *residentCapturer) capture(req serveRequest, reply *serveReply) (a, b, pngData []byte) {
	reply.StartNS = s.d.mono()
	if reply.StartNS == 0 {
		reply.Error = "clock_unavailable"
		return nil, nil, nil
	}
	s.seq++
	reply.Seq = s.seq
	var trace *nativeTrace
	if s.stamps != nil {
		reply.JoinID = s.stamps.prefix + ":" + strconv.FormatUint(s.seq, 10)
		trace = &nativeTrace{mono: s.d.mono}
	}
	if err := s.connect(); err != nil {
		s.disconnect()
		reply.Error = "capture_failed"
	} else {
		var err error
		a, b, err = captureResidentPair(s.server, s.d.read, s.xid, trace)
		if err == nil {
			err = s.server.idle()
		}
		if err != nil {
			s.disconnect()
			reply.Error = "capture_failed"
		} else if req.PNG {
			pngData, err = encodePairPNG(a, b, trace)
			if err != nil {
				reply.Error = "png_failed"
			}
		}
	}
	reply.EndNS = s.d.mono()
	if reply.EndNS <= reply.StartNS {
		reply.Error = "clock_unavailable"
	}
	if trace != nil && s.stamps.append(trace, req, reply) != nil {
		reply.Error = "stamps_failed"
	}
	if reply.Error != "" {
		return nil, nil, nil
	}
	reply.PairBytes = 16 + int64(len(a)) + int64(len(b))
	reply.PNGBytes = len(pngData)
	return a, b, pngData
}

func captureResidentPair(srv residentImageServer, read func() ([]byte, error), xid uint32, trace *nativeTrace) ([]byte, []byte, error) {
	var g imageGeometry
	pairStarted := false
	a, b, err := capturePairWithImage(srv, read, grabLimit, func() error {
		var err error
		trace.mark("native_geometry_begin")
		g, err = srv.geometry(xid)
		if err == nil {
			trace.mark("native_pair_begin")
			pairStarted = true
		}
		return err
	}, func() ([]byte, error) { return srv.imageAt(g) })
	if pairStarted {
		trace.mark("native_pair_end")
	}
	return a, b, err
}

func encodePairPNG(a, b []byte, trace *nativeTrace) ([]byte, error) {
	ah, err := ramcap.ParseHeader(a)
	if err != nil {
		return nil, err
	}
	bh, err := ramcap.ParseHeader(b)
	if err != nil {
		return nil, err
	}
	rgb, err := ramcap.Crop(a, ah, int(bh.RootX), int(bh.RootY), bh.Width, bh.Height)
	if err != nil {
		return nil, err
	}
	digest, err := ramcap.FrameSHA256(b, bh)
	if err != nil {
		return nil, err
	}
	if sha256.Sum256(rgb) != digest {
		return nil, errors.New("E_TORN")
	}
	trace.mark("native_rgb_ready")
	img := image.NewNRGBA(image.Rect(0, 0, bh.Width, bh.Height))
	for i := range bh.Width * bh.Height {
		copy(img.Pix[i*4:i*4+3], rgb[i*3:i*3+3])
		img.Pix[i*4+3] = 255
	}
	var out bytes.Buffer
	trace.mark("native_png_begin")
	err = png.Encode(&out, img)
	trace.mark("native_png_end")
	return out.Bytes(), err
}
