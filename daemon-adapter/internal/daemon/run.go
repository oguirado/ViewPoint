package daemon

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"metaviewer/daemon-adapter/internal/capsule"
	"metaviewer/daemon-adapter/internal/cli"
	"metaviewer/daemon-adapter/internal/ipc"
	"metaviewer/daemon-adapter/internal/measurement"
	"os"
	"runtime/debug"
)

type Command func(context.Context, json.RawMessage) error

// Commands declares internal routing only; it grants no wire authority.
func Commands() map[string]Command {
	cap := capsule.New(nil, nil)
	// [TARGET, unit decision] Until native profile/session configuration is
	// supplied, every route shares the backend's typed configuration refusal.
	table := map[string]Command{}
	for _, op := range []string{"create", "list", "destroy", "take_control", "release_control", "input", "frame_subscribe", "frame_unsubscribe", "view", "login", "view-stop", "record_start", "record_stop", "screenshot"} {
		table[op] = func(ctx context.Context, params json.RawMessage) error {
			_, err := cap.Handle(ctx, capsule.Request{Schema: "surface_request/v0.2", Op: op, Params: params})
			return err
		}
	}
	return table
}

// [TARGET, unit decision] Runtime is the explicit authority integration seam.
// The executable supplies an environment-built client runtime; explicit listener
// runtimes remain available to embedders.
type Runtime struct {
	Config       ipc.Config
	Policy       ipc.Policy
	Handler      ipc.Handler
	Client       bool
	Streaming    bool
	Registration ipc.Envelope
	Close        func()
}

func Run(ctx context.Context, args []string, stderr io.Writer, configured ...Runtime) int {
	if dir := os.Getenv("VP_MEAS_DIR"); dir != "" {
		return runMeasured(ctx, args, stderr, configured, dir)
	}
	return run(ctx, args, stderr, configured)
}

func runMeasured(ctx context.Context, args []string, stderr io.Writer, configured []Runtime, dir string) int {
	var config struct {
		Transport ipc.Config
		Client    bool
		Streaming bool
	}
	var build string
	if len(configured) == 1 {
		r := configured[0]
		config.Transport, config.Client, config.Streaming = r.Config, r.Client, r.Streaming
		if r.Client {
			// The production constructors already bind this revision to the
			// adapter's validated registration.
			var hello struct {
				Schema, Component string
				Commit            string `json:"component_commit"`
			}
			if json.Unmarshal(r.Registration.Body, &hello) == nil && hello.Schema == "hello/v0.2" && hello.Component == "daemon" {
				build = hello.Commit
			}
		}
	}
	if build == "" {
		build = os.Getenv("MV_COMPONENT_COMMIT")
		if build == "" {
			if info, ok := debug.ReadBuildInfo(); ok {
				for _, setting := range info.Settings {
					if setting.Key == "vcs.revision" {
						build = setting.Value
						break
					}
				}
			}
		}
	}
	argv := append([]string{os.Args[0]}, args...)
	sink, err := measurement.Open(dir, build, argv, config, monotonic)
	if err != nil {
		return run(ctx, args, stderr, configured)
	}
	ok := false
	defer func() { _ = sink.Close(ok) }()
	if len(configured) == 1 && configured[0].Handler != nil {
		r := configured[0]
		r.Handler = measureSurface(r.Handler, sink)
		configured = []Runtime{r}
	}
	status := run(ctx, args, stderr, configured)
	ok = status == 0
	return status
}

func measureSurface(handler ipc.Handler, sink *measurement.Recorder) ipc.Handler {
	return func(ctx context.Context, request ipc.Envelope) ([]json.RawMessage, error) {
		var body struct {
			Schema, Op string
			Params     struct {
				ProposalID string `json:"proposal_id"`
			}
		}
		if json.Unmarshal(request.Body, &body) != nil || body.Schema != "surface_request/v0.2" {
			return handler(ctx, request)
		}
		var op measurement.Operation
		switch body.Op {
		case "list":
			op = measurement.SurfaceList
		case "input":
			op = measurement.SurfaceInput
		default:
			return handler(ctx, request)
		}
		started := sink.Begin(op)
		replies, err := handler(ctx, request)
		var reason measurement.Censor
		var fault *cli.Fault
		switch {
		case errors.Is(err, context.DeadlineExceeded), ctx.Err() == context.DeadlineExceeded, errors.As(err, &fault) && fault != nil && fault.Code == "timeout":
			reason = measurement.Timeout
		case errors.Is(err, context.Canceled), ctx.Err() == context.Canceled:
			reason = measurement.Drop
		}
		sink.Finish(op, started, body.Params.ProposalID, reason)
		return replies, err
	}
}

func run(ctx context.Context, args []string, stderr io.Writer, configured []Runtime) int {
	if len(configured) == 1 && configured[0].Close != nil {
		defer configured[0].Close()
	}
	if stderr == nil {
		return 2
	}
	if len(args) != 0 {
		fmt.Fprintln(stderr, "adapter: unsupported arguments")
		return 2
	}
	if err := ctx.Err(); err != nil {
		fmt.Fprintln(stderr, "adapter: startup cancelled")
		return 2
	}
	if len(configured) > 1 {
		fmt.Fprintln(stderr, "adapter: one runtime required")
		return 2
	}
	if len(configured) == 1 {
		runtime := configured[0]
		if runtime.Policy == nil || runtime.Handler == nil {
			fmt.Fprintln(stderr, "adapter: policy and handler required")
			return 2
		}
		if runtime.Client {
			connect := ipc.Connect
			if runtime.Streaming {
				connect = connectStreaming
			}
			if err := connect(ctx, runtime.Config, runtime.Policy, runtime.Registration, runtime.Handler); err != nil {
				fmt.Fprintln(stderr, err)
				return 2
			}
			return 0
		}
		listener, err := ipc.Listen(ctx, runtime.Config)
		if err == nil {
			err = ipc.Serve(ctx, listener, runtime.Config, runtime.Policy, runtime.Handler, stderr)
		}
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 2
		}
		return 0
	}
	_ = Commands()
	fmt.Fprintln(stderr, cli.Unsupported("authority policy: authenticated sender binding, durable replay and outbound identity"))
	return 2
}
