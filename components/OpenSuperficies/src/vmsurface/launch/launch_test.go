package launch

import (
	"reflect"
	"strings"
	"testing"
)

func TestArgsGolden(t *testing.T) {
	got, err := Args(Config{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.ext4"})
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"-machine", "virt-8.2,accel=kvm,gic-version=host", "-cpu", "host,pmu=off", "-smp", "4", "-m", "6144", "-nodefaults", "-no-user-config", "-display", "none", "-monitor", "none", "-sandbox", "on,obsolete=deny,elevateprivileges=deny,spawn=deny,resourcecontrol=deny", "-kernel", "/usr/local/share/srf-vm/Image", "-append", "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init", "-drive", "file=/profile/disk.ext4,if=none,format=raw,id=profile", "-device", "virtio-blk-device,drive=profile", "-drive", "file=/usr/local/share/srf-vm/root.raw,if=none,format=raw,readonly=on,id=root", "-device", "virtio-blk-device,drive=root", "-device", "virtio-serial-device"}
	for _, p := range []string{"control", "agent", "view"} {
		want = append(want, "-chardev", "socket,id="+p+",path=/run/newton-tenant/"+p+".sock,server=on,wait=off", "-device", "virtserialport,chardev="+p+",name=opensuperficies."+p)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("argv\ngot %q\nwant %q", got, want)
	}
	if strings.Contains(strings.Join(got, " "), "netdev") {
		t.Fatal("network device")
	}
}
func TestArgsRootIsLastVirtioBlockDevice(t *testing.T) {
	args, err := Args(Config{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.ext4"})
	if err != nil {
		t.Fatal(err)
	}
	var devices []string
	for i := 0; i+1 < len(args); i++ {
		if args[i] == "-device" && strings.HasPrefix(args[i+1], "virtio-blk-device,") {
			devices = append(devices, args[i+1])
		}
	}
	if len(devices) != 2 || devices[len(devices)-1] != "virtio-blk-device,drive=root" {
		t.Fatalf("root must be the last virtio-blk device, got %q", devices)
	}
}

func TestArgsReject(t *testing.T) {
	for _, c := range []Config{
		{},
		{CPUs: 6, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.ext4"},
		{CPUs: 4, MemoryMiB: 7169, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.ext4"},
		{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/var/run/srf,bad", Profile: "/profile/disk.ext4"},
		{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.qcow2", ProfileFormat: "vmdk"},
		{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.qcow2", GuestDir: "/bad,dir"},
		{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.qcow2", DataDir: "/bad/../dir"},
	} {
		if _, err := Args(c); err == nil {
			t.Fatalf("accepted %+v", c)
		}
	}
}

func TestArgsDirectClosureAndQCOW2(t *testing.T) {
	cfg := Config{
		CPUs:          4,
		MemoryMiB:     6144,
		RuntimeDir:    "/var/run/srf/rt-1",
		Profile:       "/var/run/srf/rt-1/private.qcow2",
		GuestDir:      "/opt/closure/guest",
		ProfileFormat: "qcow2",
		DataDir:       "/opt/closure/qemu/share/qemu",
	}
	got, err := Args(cfg)
	if err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(got, " ")
	for _, want := range []string{
		"-machine virt-8.2,accel=kvm,gic-version=host -cpu host,pmu=off",
		"-L /opt/closure/qemu/share/qemu",
		"-kernel /opt/closure/guest/Image",
		"-drive file=/var/run/srf/rt-1/private.qcow2,if=none,format=qcow2,id=profile",
		"-drive file=/opt/closure/guest/root.raw,if=none,format=raw,readonly=on,id=root",
		"virtio-blk-device",
		"virtio-serial-device",
	} {
		if !strings.Contains(joined, want) {
			t.Fatalf("missing %q in %q", want, got)
		}
	}
	fdGot, err := BoundFDArgs(cfg)
	if err != nil {
		t.Fatal(err)
	}
	fdJoined := strings.Join(fdGot, " ")
	for _, want := range []string{
		"-kernel /proc/self/fd/5",
		"-add-fd fd=6,set=1,opaque=/var/run/srf/rt-1/private.qcow2",
		"-add-fd fd=7,set=1,opaque=/var/run/srf/rt-1/private.qcow2",
		"-drive file=/dev/fdset/1,if=none,format=qcow2,id=profile",
		"-add-fd fd=8,set=2,opaque=/opt/closure/guest/root.raw",
		"-drive file=/dev/fdset/2,if=none,format=raw,readonly=on,id=root",
	} {
		if !strings.Contains(fdJoined, want) {
			t.Fatalf("missing %q in %q", want, fdGot)
		}
	}
}

func TestArgsRootSelectionIndependentOfDeviceName(t *testing.T) {
	args, err := Args(Config{CPUs: 4, MemoryMiB: 6144, RuntimeDir: "/run/newton-tenant", Profile: "/profile/disk.ext4"})
	if err != nil {
		t.Fatal(err)
	}
	for i, arg := range args {
		if strings.Contains(arg, "root=/dev/") {
			t.Fatalf("device-dependent root: %q", arg)
		}
		if arg == "-append" && args[i+1] != "console=ttyAMA0 root=PARTUUID=c0ffee00-5a1e-4d0e-9e00-0e5f0a70c001 ro init=/init" {
			t.Fatalf("unexpected cmdline: %q", args[i+1])
		}
	}
}
