// Package launch builds the offline, network-free VM capsule QEMU command.
package launch

import (
	"opensuperficies.local/srf/src/vmsurface/proto"
	"path/filepath"
	"regexp"
	"strconv"
)

type Config struct {
	CPUs, MemoryMiB     int
	RuntimeDir, Profile string
	GuestDir            string
	ProfileFormat       string
	DataDir             string
}

var safePath = regexp.MustCompile(`^/[A-Za-z0-9_./-]+$`)

// Args returns arguments only; the caller executes the pinned QEMU binary directly.
func Args(c Config) ([]string, error) {
	guestDir := c.GuestDir
	if guestDir == "" {
		guestDir = "/usr/local/share/srf-vm"
	}
	format := c.ProfileFormat
	if format == "" {
		format = "raw"
	}
	if c.CPUs < 1 || c.CPUs > 5 || c.MemoryMiB < 512 || c.MemoryMiB > 7168 ||
		!safePath.MatchString(c.RuntimeDir) || !safePath.MatchString(c.Profile) || !safePath.MatchString(guestDir) ||
		filepath.Clean(c.RuntimeDir) != c.RuntimeDir || filepath.Clean(c.Profile) != c.Profile || filepath.Clean(guestDir) != guestDir ||
		(format != "raw" && format != "qcow2") ||
		(c.DataDir != "" && (!safePath.MatchString(c.DataDir) || filepath.Clean(c.DataDir) != c.DataDir)) {
		return nil, &proto.Error{Code: 2, Detail: "AUSENTE — invalid VM launch configuration"}
	}
	// Retain profile-first ordering as defence in depth for reverse virtio-mmio
	// enumeration; PARTUUID selects the root independently of device names.
	a := []string{"-machine", "virt-8.2,accel=kvm,gic-version=host", "-cpu", "host,pmu=off", "-smp", strconv.Itoa(c.CPUs), "-m", strconv.Itoa(c.MemoryMiB), "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"}
	if c.DataDir != "" {
		a = append(a, "-L", c.DataDir)
	}
	a = append(a, "-kernel", filepath.Join(guestDir, "Image"), "-append", "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init", "-drive", "file="+c.Profile+",if=none,format="+format+",id=profile", "-device", "virtio-blk-device,drive=profile", "-drive", "file="+filepath.Join(guestDir, "root.raw")+",if=none,format=raw,readonly=on,id=root", "-device", "virtio-blk-device,drive=root", "-device", "virtio-serial-device")
	for _, p := range []string{"control", "agent", "view"} {
		a = append(a, "-chardev", "socket,id="+p+",path="+filepath.Join(c.RuntimeDir, p+".sock")+",server=on,wait=off", "-device", "virtserialport,chardev="+p+",name=opensuperficies."+p)
	}
	return a, nil
}

// BoundFDArgs returns QEMU arguments that consume pre-verified inherited file
// descriptors (/proc/self/fd/5 for kernel Image, fd 6+7 in /dev/fdset/1 for
// writable disk, fd 8 in /dev/fdset/2 for read-only root.raw) instead of
// reopening mutable filesystem pathnames.
func BoundFDArgs(c Config) ([]string, error) {
	guestDir := c.GuestDir
	if guestDir == "" {
		guestDir = "/usr/local/share/srf-vm"
	}
	format := c.ProfileFormat
	if format == "" {
		format = "raw"
	}
	if _, err := Args(c); err != nil {
		return nil, err
	}
	rootRaw := filepath.Join(guestDir, "root.raw")
	a := []string{"-machine", "virt-8.2,accel=kvm,gic-version=host", "-cpu", "host,pmu=off", "-smp", strconv.Itoa(c.CPUs), "-m", strconv.Itoa(c.MemoryMiB), "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny"}
	if c.DataDir != "" {
		a = append(a, "-L", c.DataDir)
	}
	a = append(a,
		"-kernel", "/proc/self/fd/5",
		"-append", "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init",
		"-add-fd", "fd=6,set=1,opaque="+c.Profile,
		"-add-fd", "fd=7,set=1,opaque="+c.Profile,
		"-drive", "file=/dev/fdset/1,if=none,format="+format+",id=profile",
		"-device", "virtio-blk-device,drive=profile",
		"-add-fd", "fd=8,set=2,opaque="+rootRaw,
		"-drive", "file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root",
		"-device", "virtio-blk-device,drive=root",
		"-device", "virtio-serial-device",
	)
	for _, p := range []string{"control", "agent", "view"} {
		a = append(a, "-chardev", "socket,id="+p+",path="+filepath.Join(c.RuntimeDir, p+".sock")+",server=on,wait=off", "-device", "virtserialport,chardev="+p+",name=opensuperficies."+p)
	}
	return a, nil
}
