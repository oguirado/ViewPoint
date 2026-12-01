package dockermanaged

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"syscall"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

// PythonLedgerConfig selects the shared ledger and the profile payload root.
// The PID budget is the total capacity allocated to PID-accounted reservations.
type PythonLedgerConfig struct {
	Root        string
	ProfileRoot string
	Script      string
	PIDBudget   uint64
}

type PythonLedger struct {
	config           PythonLedgerConfig
	offlineTelemetry string
}

var _ RecoveryLedger = (*PythonLedger)(nil)
var ledgerProfile = regexp.MustCompile(`^[a-z0-9][a-z0-9-]{1,39}$`)

func NewPythonLedger(config PythonLedgerConfig) (*PythonLedger, error) {
	for _, path := range []string{config.Root, config.ProfileRoot, config.Script} {
		real, err := filepath.EvalSymlinks(path)
		if err != nil || !filepath.IsAbs(path) || filepath.Clean(path) != path || real != path {
			return nil, errors.New("Python capsule ledger requires canonical absolute paths")
		}
	}
	if err := checkPrivateDir(config.Root); err != nil {
		return nil, err
	}
	if err := checkPrivateDir(config.ProfileRoot); err != nil {
		return nil, err
	}
	if config.PIDBudget == 0 || config.PIDBudget > 1<<53-1 {
		return nil, errors.New("Python capsule ledger requires an explicit positive PID budget")
	}
	return &PythonLedger{config: config}, nil
}

type ledgerRequest struct {
	Reservation dockercapsule.Reservation     `json:"reservation"`
	OwnerPID    int                           `json:"owner_pid"`
	WriteRoot   string                        `json:"write_root,omitempty"`
	Witness     *dockercapsule.WitnessVerdict `json:"witness,omitempty"`
}

type ledgerResponse struct {
	ID     string                      `json:"id"`
	Code   string                      `json:"code"`
	Detail string                      `json:"detail"`
	State  dockercapsule.RecoveryState `json:"state"`
	Peers  []dockercapsule.Reservation `json:"peers"`
	Action string                      `json:"action"`
}

type LedgerRefusal struct{ Code, Detail string }

func (e *LedgerRefusal) Error() string { return e.Code + ": " + e.Detail }

func (l *PythonLedger) call(ctx context.Context, operation string, request ledgerRequest) (ledgerResponse, error) {
	var response ledgerResponse
	request.OwnerPID = os.Getpid()
	input, err := json.Marshal(request)
	if err != nil {
		return response, err
	}
	args := []string{"-I", l.config.Script, operation, "--root", l.config.Root, "--pid-budget", fmt.Sprint(l.config.PIDBudget)}
	if l.offlineTelemetry != "" {
		args = append(args, "--offline-telemetry", l.offlineTelemetry)
	}
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/usr/bin/python3", args...)
	cmd.Env = []string{"PATH=/usr/bin:/bin"}
	cmd.Stdin = bytes.NewReader(input)
	limit := 16384
	if operation == "peers" {
		limit = maxCustodyRecord
	}
	stdout := &cappedBuffer{limit: limit}
	cmd.Stdout = stdout
	if err := cmd.Run(); err != nil {
		return response, fmt.Errorf("Python capsule ledger %s: %w", operation, err)
	}
	if stdout.overflow || json.Unmarshal(stdout.buf.Bytes(), &response) != nil {
		return response, errors.New("unverified Python capsule ledger response")
	}
	if response.Code == "PSI_PRESSURE_EXCEEDED" {
		return response, fmt.Errorf("%w: %s", dockercapsule.ErrPSIPressureExceeded, response.Detail)
	}
	if response.Code != "" {
		return response, &LedgerRefusal{response.Code, response.Detail}
	}
	return response, nil
}

func (l *PythonLedger) checkExchange(profile, exchange string) error {
	if !ledgerProfile.MatchString(profile) || exchange != filepath.Join(l.config.ProfileRoot, profile, "exchange") {
		return errors.New("exchange directory must bind the ledger's exact profile payload")
	}
	return nil
}

func (l *PythonLedger) CheckPSI(ctx context.Context) error {
	_, err := l.call(ctx, "psi", ledgerRequest{})
	return err
}

func (l *PythonLedger) Reserve(ctx context.Context, r dockercapsule.ReservationRequest) (dockercapsule.Reservation, error) {
	if !ledgerProfile.MatchString(r.ProfileID) {
		return dockercapsule.Reservation{}, errors.New("invalid ledger profile")
	}
	res := dockercapsule.Reservation{ReservationRequest: r}
	out, err := l.call(ctx, "reserve", ledgerRequest{Reservation: res, WriteRoot: filepath.Join(l.config.ProfileRoot, r.ProfileID)})
	res.ID = out.ID
	return res, err
}

func (l *PythonLedger) Release(context.Context, dockercapsule.Reservation) error {
	return dockercapsule.ErrCleanupUnproven
}

func (l *PythonLedger) ReleaseWithWitness(ctx context.Context, proof dockercapsule.WitnessVerdict) error {
	_, err := l.call(ctx, "release", ledgerRequest{Reservation: proof.Reservation, Witness: &proof})
	return err
}

func (l *PythonLedger) peerReservations(ctx context.Context) ([]dockercapsule.Reservation, error) {
	out, err := l.call(ctx, "peers", ledgerRequest{})
	return out.Peers, err
}

func (l *PythonLedger) handoffCreate(ctx context.Context, r dockercapsule.Reservation) error {
	_, err := l.call(ctx, "handoff-create", ledgerRequest{Reservation: r})
	return err
}

func (l *PythonLedger) LockRecovery(ctx context.Context, r dockercapsule.Reservation) (dockercapsule.RecoveryState, func(), error) {
	if !ledgerProfile.MatchString(r.ProfileID) {
		return "", nil, errors.New("invalid recovery profile")
	}
	lock := filepath.Join(l.config.Root, ".docker-recovery-"+r.ProfileID)
	fd, err := syscall.Open(lock, syscall.O_CLOEXEC|syscall.O_CREAT|syscall.O_NOFOLLOW|syscall.O_RDWR, 0600)
	if err != nil {
		return "", nil, err
	}
	closeLock := func() { _ = syscall.Close(fd) }
	var st syscall.Stat_t
	if err := syscall.Fstat(fd, &st); err != nil || st.Mode != syscall.S_IFREG|0600 || st.Uid != uint32(os.Getuid()) || st.Nlink != 1 {
		closeLock()
		return "", nil, errors.New("recovery lock custody mismatch")
	}
	if err := syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		closeLock()
		return "", nil, err
	}
	out, err := l.call(ctx, "check", ledgerRequest{Reservation: r})
	if err != nil {
		closeLock()
		return "", nil, err
	}
	return out.State, closeLock, nil
}

func (l *PythonLedger) HoldRecovery(ctx context.Context, r dockercapsule.Reservation) error {
	_, err := l.call(ctx, "hold", ledgerRequest{Reservation: r})
	return err
}

func (l *PythonLedger) PreviewPreDispatchReclaim(ctx context.Context, r dockercapsule.Reservation) (string, error) {
	out, err := l.call(ctx, "preview", ledgerRequest{Reservation: r})
	return out.Action, err
}

func (l *PythonLedger) ProveNeverAllocated(context.Context, dockercapsule.Reservation) (bool, error) {
	// An empty Docker inventory cannot prove the outcome of an issued create.
	return false, nil
}
