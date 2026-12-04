// srf-vm-entry is the direct-QEMU VM supervisor, container PID 1, and exact-path relay shims.
package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"opensuperficies.local/srf/src/vmsurface/helpers"
	"opensuperficies.local/srf/src/vmsurface/proto"
	"opensuperficies.local/srf/src/vmsurface/resolvedplan"
	"os"
	"os/signal"
	"path/filepath"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"
)

var nativeCapsuleRE = regexp.MustCompile(`^srf-vm-[a-z0-9][a-z0-9-]{0,39}$`)

func run(ctx context.Context, name string, args []string) int {
	agentSock := "/run/newton-tenant/vm-agent.sock"
	if override := os.Getenv("SRF_VM_AGENT_SOCK"); override != "" && resolvedplan.ValidSafePath(override) {
		agentSock = override
	}
	shimEnv := os.Environ()
	switch name {
	case "srf-vm-entry", "identity-entrypoint.sh":
		if len(args) == 0 {
			env := map[string]string{}
			for _, s := range os.Environ() {
				k, v, _ := strings.Cut(s, "=")
				env[k] = v
			}
			return exitFromBoot(boot(ctx, env, os.Stdout))
		}
		if name == "srf-vm-entry" && args[0] == "--native-vm-capsule" {
			return runNativeOpener(ctx, args, os.Stdout)
		}
		if name == "srf-vm-entry" && len(args) == 3 && args[0] == "--retire-scope" && args[1] == "--resolved-plan" {
			return runRetireScope(args[2])
		}
		if name == "srf-vm-entry" && len(args) == 4 && args[0] == "logs" && args[1] == "--tail" {
			return runTailLogs(args[2], args[3], os.Stdout)
		}
		if name == "srf-vm-entry" && len(args) >= 4 && args[0] == "--shim" {
			sock, envList, tool, toolArgs, ok := parseShimArgs(args[1:])
			if !ok {
				return 2
			}
			agentSock = sock
			shimEnv = envList
			name = tool
			args = toolArgs
			if name == "identity-entrypoint.sh" && (len(args) != 1 || (args[0] != "xpra-start" && args[0] != "xpra-stop")) {
				return 2
			}
			break
		}
		if name == "srf-vm-entry" || len(args) != 1 || (args[0] != "xpra-start" && args[0] != "xpra-stop") {
			return 2
		}
	case "xdotool", "python3", "srf-fbread":
	default:
		return 2
	}
	argv := append([]string{name}, args...)
	o := proto.Open{Argv: argv, Env: proto.ForwardEnv(shimEnv)}
	if name == "python3" && len(args) >= 3 && args[0] == "-I" && args[1] == "-u" {
		o.StdinCap = -1
	}
	deadline, e := proto.Allowed(o, helpers.Hashes())
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		var p *proto.Error
		if errors.As(e, &p) {
			return p.Code
		}
		return 2
	}
	if deadline > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, shimDeadline(deadline))
		defer cancel()
	}
	c, e := (&net.Dialer{Timeout: 5 * time.Second}).DialContext(ctx, "unix", agentSock)
	if e != nil {
		return 6
	}
	return client(ctx, c, o, os.Stdin, os.Stdout, os.Stderr)
}

func exitFromBoot(e error) int {
	if e == nil {
		return 0
	}
	fmt.Fprintln(os.Stderr, e)
	var p *proto.Error
	if errors.As(e, &p) {
		return p.Code
	}
	return 3
}

func runNativeOpener(ctx context.Context, args []string, out io.Writer) int {
	var capsule, planPath, scopePath, diskPath, profileDir, viewDir, kvmGID string
	env := map[string]string{}
	for i := 0; i < len(args); i += 2 {
		if i+1 >= len(args) {
			return 2
		}
		k, v := args[i], args[i+1]
		switch k {
		case "--native-vm-capsule":
			capsule = v
		case "--resolved-plan":
			planPath = v
		case "--scope":
			scopePath = v
		case "--writable-disk":
			diskPath = v
		case "--profile-dir":
			profileDir = v
		case "--view-dir":
			viewDir = v
		case "--kvm-gid":
			kvmGID = v
		case "--env":
			ek, ev, ok := strings.Cut(v, "=")
			if !ok || ek == "" || env[ek] != "" {
				return 2
			}
			env[ek] = ev
		default:
			return 2
		}
	}
	if !nativeCapsuleRE.MatchString(capsule) || planPath == "" || scopePath == "" || diskPath == "" || profileDir == "" || viewDir == "" || kvmGID == "" {
		return 2
	}
	plan, err := resolvedplan.Load(planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 2
	}
	if (plan.CapsuleName != "" && plan.CapsuleName != capsule) || plan.Scope.Path != scopePath || plan.WritableDisk.Path != diskPath || plan.KVMGID != kvmGID || filepath.Dir(plan.ViewSocket) != filepath.Clean(viewDir) {
		fmt.Fprintln(os.Stderr, "AUSENTE — native opener arguments disagree with resolved plan")
		return 2
	}
	if len(plan.ExpectedEntryArgv) > 0 {
		actualArgv := append([]string{plan.EntryBinary.Path}, args...)
		if !reflect.DeepEqual(actualArgv, plan.ExpectedEntryArgv) {
			fmt.Fprintln(os.Stderr, "AUSENTE — native opener argv disagrees with sealed plan")
			return 2
		}
	}
	env["SRF_VM_RESOLVED_PLAN"] = planPath
	return exitFromBoot(boot(ctx, env, out))
}

func runRetireScope(planPath string) int {
	plan, err := resolvedplan.Load(planPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 2
	}
	if err := resolvedplan.RetireVerifiedPlanScope(bootIDPath, plan); err != nil {
		fmt.Fprintln(os.Stderr, err)
		return 6
	}
	return 0
}

func parseShimArgs(args []string) (string, []string, string, []string, bool) {
	if len(args) < 3 || !resolvedplan.ValidSafePath(args[0]) {
		return "", nil, "", nil, false
	}
	sock := args[0]
	var envList []string
	i := 1
	for i < len(args) {
		if args[i] == "--" {
			i++
			break
		}
		if args[i] == "--shim-env" && i+1 < len(args) && strings.Contains(args[i+1], "=") {
			envList = append(envList, args[i+1])
			i += 2
			continue
		}
		return "", nil, "", nil, false
	}
	if i >= len(args) {
		return "", nil, "", nil, false
	}
	tool := args[i]
	switch tool {
	case "xdotool", "python3", "srf-fbread", "identity-entrypoint.sh":
	default:
		return "", nil, "", nil, false
	}
	return sock, envList, tool, args[i+1:], true
}

func runTailLogs(tailStr, logPath string, out io.Writer) int {
	n, err := strconv.Atoi(tailStr)
	if err != nil || n < 1 || n > 1000 || !resolvedplan.ValidSafePath(logPath) {
		return 2
	}
	fd, err := syscall.Open(logPath, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return 4
	}
	f := os.NewFile(uintptr(fd), logPath)
	defer f.Close()
	var st syscall.Stat_t
	if err = syscall.Fstat(fd, &st); err != nil || st.Mode&syscall.S_IFMT != syscall.S_IFREG || st.Uid != uint32(os.Geteuid()) || st.Size > 1<<20 {
		return 4
	}
	raw, err := io.ReadAll(io.LimitReader(f, (1<<20)+1))
	if err != nil || int64(len(raw)) > 1<<20 {
		return 4
	}
	text := strings.TrimSuffix(string(raw), "\n")
	if text == "" {
		return 0
	}
	lines := strings.Split(text, "\n")
	if len(lines) > n {
		lines = lines[len(lines)-n:]
	}
	_, _ = io.WriteString(out, strings.Join(lines, "\n")+"\n")
	return 0
}

// shimDeadline reserves a second for the agent to report its policy timeout.
// Policy entries must leave this deadline strictly inside the surface wrapper.
// A zero policy is the cancellable record stream and has no time deadline.
func shimDeadline(policyMS int64) time.Duration {
	if policyMS == 0 {
		return 0
	}
	return time.Duration(policyMS)*time.Millisecond + time.Second
}

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer cancel()
	os.Exit(run(ctx, filepath.Base(os.Args[0]), os.Args[1:]))
}
