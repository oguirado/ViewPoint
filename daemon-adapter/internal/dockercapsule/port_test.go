package dockercapsule_test

import (
	"context"
	"errors"
	"reflect"
	"testing"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
	"metaviewer/daemon-adapter/internal/dockermanaged"
)

func validatePortCommand(argv []string, cwd string, env map[string]string, timeoutMS int) error {
	return dockermanaged.ValidateCommandSpec(dockermanaged.DefaultCapability("aarch64"), argv, cwd, env, timeoutMS)
}

func TestCommandPortPolicyAndValidation(t *testing.T) {
	req := dockercapsule.CommandRequest{
		JobID: "job-test", Argv: []string{"/bin/sh", "-c", "printf %s 'a; $(literal)'", "-i"},
		Cwd: "/profile", TimeoutMS: 1000, Env: map[string]string{"LANG": "C"},
		ExpectedArtifactRelpath: "result.txt",
	}
	dispatches := 0
	dispatch := func(_ context.Context, capsuleID string, received dockercapsule.CommandRequest) (*dockermanaged.CommandSummary, *dockermanaged.ArtifactRef, error) {
		dispatches++
		if capsuleID != "capsule-test" || !reflect.DeepEqual(received, req) {
			t.Fatalf("dispatcher received capsule=%s request=%#v", capsuleID, received)
		}
		return &dockermanaged.CommandSummary{}, nil, nil
	}
	for _, denyShells := range []bool{false, true} {
		port, err := dockercapsule.NewCommandPort("capsule-test", denyShells, validatePortCommand, dispatch)
		if err != nil {
			t.Fatal(err)
		}
		_, _, err = port.Run(context.Background(), req)
		if denyShells && !errors.Is(err, dockercapsule.ErrShellDenied) || !denyShells && err != nil {
			t.Fatalf("denyShells=%t got %v", denyShells, err)
		}
		for _, invalid := range []struct {
			name string
			edit func(*dockercapsule.CommandRequest)
			code string
		}{
			{"relative executable", func(r *dockercapsule.CommandRequest) { r.Argv = []string{"bin/sh"} }, dockermanaged.CodeInvalidArgv},
			{"cwd", func(r *dockercapsule.CommandRequest) { r.Cwd = "/outside" }, dockermanaged.CodeInvalidCwd},
			{"environment", func(r *dockercapsule.CommandRequest) { r.Env = map[string]string{"LD_PRELOAD": "x"} }, dockermanaged.CodeInvalidEnv},
			{"timeout", func(r *dockercapsule.CommandRequest) { r.TimeoutMS = 60001 }, dockermanaged.CodeInvalidArgv},
		} {
			bad := req
			invalid.edit(&bad)
			_, _, err := port.Run(context.Background(), bad)
			var refusal *dockermanaged.RefusalError
			if !errors.As(err, &refusal) || refusal.Code != invalid.code {
				t.Errorf("%s (denyShells=%t): got %v, want %s", invalid.name, denyShells, err, invalid.code)
			}
		}
	}
	if dispatches != 1 {
		t.Fatalf("dispatches=%d, want 1", dispatches)
	}
}

func TestCommandPortCancelRetainsActiveSlotUntilDispatchReturns(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	started, cancelled, finish := make(chan struct{}), make(chan struct{}), make(chan struct{}, 1)
	defer func() { finish <- struct{}{} }()
	dispatch := func(ctx context.Context, _ string, req dockercapsule.CommandRequest) (*dockermanaged.CommandSummary, *dockermanaged.ArtifactRef, error) {
		if req.JobID == "job-first" {
			close(started)
			<-ctx.Done()
			close(cancelled)
			<-finish
			return nil, nil, ctx.Err()
		}
		return &dockermanaged.CommandSummary{}, nil, nil
	}
	port, err := dockercapsule.NewCommandPort("capsule-test", false, validatePortCommand, dispatch)
	if err != nil {
		t.Fatal(err)
	}
	first := dockercapsule.CommandRequest{JobID: "job-first", Argv: []string{"/usr/bin/true"}, Cwd: "/profile", TimeoutMS: 1000}
	second := first
	second.JobID = "job-second"
	done := make(chan error, 1)
	go func() {
		_, _, err := port.Run(ctx, first)
		done <- err
	}()
	wait := func(done <-chan struct{}) {
		t.Helper()
		select {
		case <-done:
		case <-ctx.Done():
			t.Fatal(ctx.Err())
		}
	}
	wait(started)
	if err := port.Cancel(second.JobID); !errors.Is(err, dockercapsule.ErrNoMatchingJob) {
		t.Fatalf("wrong job cancel: %v", err)
	}
	if err := port.Cancel(first.JobID); err != nil {
		t.Fatal(err)
	}
	wait(cancelled)
	if _, _, err := port.Run(ctx, second); !errors.Is(err, dockercapsule.ErrCommandInFlight) {
		t.Fatalf("overlapping run: %v", err)
	}
	finish <- struct{}{}
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatalf("first run: %v", err)
		}
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
	if _, _, err := port.Run(ctx, second); err != nil {
		t.Fatalf("run after cleanup: %v", err)
	}
}
