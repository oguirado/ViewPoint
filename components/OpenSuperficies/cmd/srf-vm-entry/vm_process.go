package main

import (
	"errors"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
	"opensuperficies.local/srf/src/vmsurface/launch"
)

func newVMCommand(c launch.Config) (*exec.Cmd, string, error) {
	runtimeDir, err := os.MkdirTemp(c.RuntimeDir, "vm-")
	if err != nil {
		return nil, "", refused(3, "private VM runtime unavailable")
	}
	c.RuntimeDir = runtimeDir
	args, err := launch.Args(c)
	if err != nil {
		return nil, "", errors.Join(err, os.Remove(runtimeDir))
	}
	cmd := exec.Command("/usr/bin/qemu-system-aarch64", args...)
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/sbin:/bin", "HOME=/home/worker", "TMPDIR=" + runtimeDir}
	cmd.Dir = filepath.Clean(runtimeDir)
	cmd.SysProcAttr = &syscall.SysProcAttr{Pdeathsig: syscall.SIGKILL}
	return cmd, runtimeDir, nil
}

type vmProcess struct {
	mu     sync.Mutex // serializes use and retirement of the retained descriptor
	cmd    *exec.Cmd
	pidfd  int
	exited chan struct{}
}

func startVM(cmd *exec.Cmd) (*vmProcess, error) {
	fd := -1
	attrs := syscall.SysProcAttr{}
	if cmd.SysProcAttr != nil {
		attrs = *cmd.SysProcAttr
	}
	attrs.Setpgid = true
	attrs.PidFD = &fd
	cmd.SysProcAttr = &attrs
	if err := cmd.Start(); err != nil {
		return nil, refused(3, "QEMU launch unavailable")
	}
	if fd < 0 {
		// No waiter or relay can have used this direct child yet.
		_ = signalOwnedHelper(cmd.Process)
		_ = cmd.Wait()
		return nil, refused(3, "QEMU process handle unavailable")
	}
	p := &vmProcess{cmd: cmd, pidfd: fd, exited: make(chan struct{})}
	go func() {
		_ = cmd.Wait()
		close(p.exited)
	}()
	return p, nil
}

func ownedChildGroup(pid int) error {
	if pid <= 1 || pid == os.Getpid() || pid == syscall.Getpgrp() {
		return syscall.EPERM
	}
	group, err := syscall.Getpgid(pid)
	if err != nil {
		return err
	}
	if group != pid {
		return syscall.EPERM
	}
	return nil
}

func signalOwnedHelper(child *os.Process) error {
	if child == nil {
		return os.ErrProcessDone
	}
	if err := ownedChildGroup(child.Pid); err != nil {
		if errors.Is(err, syscall.ESRCH) {
			return os.ErrProcessDone
		}
		return err
	}
	return child.Kill()
}

func (p *vmProcess) ownsPeer(conn *net.UnixConn) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.pidfd < 0 {
		return false
	}
	socket, err := conn.SyscallConn()
	if err != nil {
		return false
	}
	var peer *unix.Ucred
	err = socket.Control(func(fd uintptr) {
		peer, _ = unix.GetsockoptUcred(int(fd), unix.SOL_SOCKET, unix.SO_PEERCRED)
	})
	if err != nil || peer == nil || int(peer.Pid) != p.cmd.Process.Pid || int(peer.Uid) != os.Geteuid() {
		return false
	}
	// If the PID has since been recycled, the retained handle is readable.
	ready, err := unix.Poll([]unix.PollFd{{Fd: int32(p.pidfd), Events: unix.POLLIN}}, 0)
	return err == nil && ready == 0
}

func (p *vmProcess) reap() error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.pidfd < 0 {
		return nil
	}
	select {
	case <-p.exited:
	default:
		err := ownedChildGroup(p.cmd.Process.Pid)
		if err == nil {
			err = unix.PidfdSendSignal(p.pidfd, syscall.SIGKILL, nil, 0)
		}
		if err != nil && !errors.Is(err, unix.ESRCH) {
			return refused(6, "owned QEMU signal failed")
		}
	}
	timer := time.NewTimer(5 * time.Second)
	defer timer.Stop()
	select {
	case <-p.exited:
		if p.cmd.ProcessState == nil {
			return refused(6, "owned QEMU wait unavailable")
		}
		_ = unix.Close(p.pidfd)
		p.pidfd = -1
		return nil
	case <-timer.C:
		return refused(6, "owned QEMU reap timed out")
	}
}
