package dockercapsule

import (
	"context"
	"errors"
)

const PerceptionLevelLabel = "metaviewer.perception_level"

var ErrUnsupportedPerception = errors.New("UNSUPPORTED: only command perception is available")

// CommandPerception exposes the level-zero command receipts and verified exchange artifacts.
type CommandPerception[Summary, Artifact any] interface {
	Run(context.Context, CommandRequest) (*Summary, *Artifact, error)
	Cancel(jobID string) error
}

func ValidatePerceptionLevel(level int) error {
	if level != 0 {
		return ErrUnsupportedPerception
	}
	return nil
}
