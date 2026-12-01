package dockercapsule

import (
	"context"
	"errors"
	"maps"
	"path"
	"regexp"
	"slices"
	"sync"
)

var (
	ErrCommandInFlight = errors.New("a capsule command is already in flight")
	ErrNoMatchingJob   = errors.New("no matching running capsule command")
	ErrShellDenied     = errors.New("INVALID_ARGV: shell executable denied by command port policy")

	jobIDPattern = regexp.MustCompile(`^job-[a-z0-9][a-z0-9._-]{0,63}$`)
)

// CommandRequest carries an argv vector and the existing managed-command inputs.
type CommandRequest struct {
	JobID                   string
	Argv                    []string
	Cwd                     string
	Env                     map[string]string
	TimeoutMS               int
	ExpectedArtifactRelpath string
}

// CommandPort is scoped to one bound capsule. The adapter owns the port and
// supplies its managed ValidateCommandSpec and RunCommand entry points. The
// latter owns the cap rechecks, Docker argv dispatch and process retirement.
type CommandPort[Summary, Artifact any] struct {
	capsuleID  string
	denyShells bool
	validate   func([]string, string, map[string]string, int) error
	dispatch   func(context.Context, string, CommandRequest) (*Summary, *Artifact, error)

	mu     sync.Mutex
	jobID  string
	cancel context.CancelFunc
}

// NewCommandPort binds a port to a capsule. denyShells opts into a basename
// deny-list for argv[0]. Dispatch must wait for the managed run to finish.
func NewCommandPort[Summary, Artifact any](
	capsuleID string,
	denyShells bool,
	validate func([]string, string, map[string]string, int) error,
	dispatch func(context.Context, string, CommandRequest) (*Summary, *Artifact, error),
) (*CommandPort[Summary, Artifact], error) {
	if !capsuleIDPattern.MatchString(capsuleID) || validate == nil || dispatch == nil {
		return nil, errors.New("command port requires a capsule identity, validator and managed dispatcher")
	}
	return &CommandPort[Summary, Artifact]{
		capsuleID: capsuleID, denyShells: denyShells, validate: validate, dispatch: dispatch,
	}, nil
}

// Run forwards the validated argv vector to the non-interactive managed exec.
// The active slot stays held until the dispatcher returns, including on cancel.
func (p *CommandPort[Summary, Artifact]) Run(ctx context.Context, req CommandRequest) (*Summary, *Artifact, error) {
	if err := ctx.Err(); err != nil {
		return nil, nil, err
	}
	req.Argv = slices.Clone(req.Argv)
	req.Env = maps.Clone(req.Env)
	if err := p.validate(req.Argv, req.Cwd, req.Env, req.TimeoutMS); err != nil {
		return nil, nil, err
	}
	if !jobIDPattern.MatchString(req.JobID) || len(req.Argv) == 0 {
		return nil, nil, errors.New("INVALID_ARGV: command port requires a valid job_id and argv")
	}
	if p.denyShells && isShell(path.Base(req.Argv[0])) {
		return nil, nil, ErrShellDenied
	}

	p.mu.Lock()
	if p.cancel != nil {
		p.mu.Unlock()
		return nil, nil, ErrCommandInFlight
	}
	runCtx, cancel := context.WithCancel(ctx)
	p.jobID, p.cancel = req.JobID, cancel
	p.mu.Unlock()
	defer func() {
		cancel()
		p.mu.Lock()
		p.jobID, p.cancel = "", nil
		p.mu.Unlock()
	}()

	return p.dispatch(runCtx, p.capsuleID, req)
}

// Cancel requests cancellation of the active job on this capsule.
func (p *CommandPort[Summary, Artifact]) Cancel(jobID string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.cancel == nil || p.jobID != jobID {
		return ErrNoMatchingJob
	}
	p.cancel()
	return nil
}

func isShell(executable string) bool {
	switch executable {
	case "ash", "bash", "csh", "dash", "fish", "hush", "ksh", "lksh", "mksh", "pdksh",
		"posh", "powershell", "pwsh", "rc", "sh", "tcsh", "yash", "zsh":
		return true
	default:
		return false
	}
}
