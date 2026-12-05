package measurement

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"syscall"
)

type streamFile struct{ *os.File }

func (f streamFile) Write(line []byte) (int, error) {
	// os.File.Write can retry a short write. A partial line poisons this
	// stream, so issue exactly one append syscall for each attempted row.
	return syscall.Write(int(f.Fd()), line)
}

func openStream(dir, run string) (appendFile, error) {
	if dir == "" {
		return nil, errors.New("measurement directory required")
	}
	dir, err := filepath.Abs(dir)
	if err != nil {
		return nil, err
	}
	if home, err := os.UserHomeDir(); err == nil {
		private := filepath.Join(home, ".config")
		if dir == private || strings.HasPrefix(dir, private+"/") {
			return nil, errors.New("private measurement directory")
		}
	}
	// Walk from a pinned directory descriptor. Neither a component symlink
	// nor replacement of an ancestor can redirect a later append.
	const dirFlags = syscall.O_RDONLY | syscall.O_DIRECTORY | syscall.O_NOFOLLOW | syscall.O_CLOEXEC
	parent, err := syscall.Open("/", dirFlags, 0)
	if err != nil {
		return nil, err
	}
	defer func() { _ = syscall.Close(parent) }()
	for part := range strings.SplitSeq(strings.TrimPrefix(filepath.Join(dir, component), "/"), "/") {
		child, err := syscall.Openat(parent, part, dirFlags, 0)
		if err == syscall.ENOENT {
			if err = syscall.Mkdirat(parent, part, 0700); err != nil && err != syscall.EEXIST {
				return nil, err
			}
			child, err = syscall.Openat(parent, part, dirFlags, 0)
		}
		if err != nil {
			return nil, err
		}
		_ = syscall.Close(parent)
		parent = child
	}
	fd, err := syscall.Openat(parent, run+".jsonl", syscall.O_WRONLY|syscall.O_CREAT|syscall.O_EXCL|syscall.O_APPEND|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0600)
	if err != nil {
		return nil, err
	}
	return streamFile{os.NewFile(uintptr(fd), component+" stream")}, nil
}
