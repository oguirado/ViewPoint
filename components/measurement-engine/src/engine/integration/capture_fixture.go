// Command capture_fixture writes recorder bytes and independent terminal bytes for offline replay tests.
package main

import (
	"encoding/json"
	"fmt"
	"os"

	"viewpoint/engine/capture"
)

type attempt struct {
	ID     uint64
	Start  uint64
	Finish uint64
}

type arm struct {
	Producer   uint64
	Attempts   []attempt
	Offers     uint64
	Milestones bool
	Cut        string
	Terminal   string
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	var arms []arm
	if err := json.NewDecoder(os.Stdin).Decode(&arms); err != nil {
		return err
	}
	for _, item := range arms {
		if err := writeArm(item); err != nil {
			return err
		}
	}
	return nil
}

func writeArm(item arm) error {
	const clock = 7
	recorder, err := capture.NewRecorder(item.Producer, 8)
	if err != nil {
		return err
	}
	var offered uint64
	if item.Milestones {
		for index, scope := range item.Attempts {
			result := recorder.OfferMAIN(uint64(index+1), capture.Boundary{
				Attempt: scope.ID, Sequence: offered + 1, TickNS: scope.Start,
				ClockDomain: clock, Stage: 1,
			})
			switch result {
			case capture.Emitted:
				offered++
			case capture.Unsampled:
			default:
				return fmt.Errorf("fixture recorder lost scope %d", index+1)
			}
		}
	} else {
		first := item.Attempts[0]
		for seq := uint64(1); seq <= item.Offers; seq++ {
			result := recorder.Offer(capture.Boundary{
				Attempt: first.ID, Sequence: seq, TickNS: first.Start,
				ClockDomain: clock, Stage: 1,
			}, true)
			if result != capture.Emitted {
				return fmt.Errorf("fixture recorder lost offer %d", seq)
			}
		}
		offered = item.Offers
	}
	recorder.Seal()
	rows := make([]capture.Record, offered)
	n := recorder.Drain(rows)
	window := capture.SequenceWindow{Last: offered}
	if offered != 0 {
		window.First = 1
	}
	replay := recorder.Reconcile(rows[:n], window)
	cut, err := os.Create(item.Cut)
	if err != nil {
		return err
	}
	err = capture.WriteCut(cut, capture.Cut{
		Producer: item.Producer, Counts: replay.Counts, Window: window, Rows: rows[:n],
	})
	closeErr := cut.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	journal, err := os.Create(item.Terminal)
	if err != nil {
		return err
	}
	for _, scope := range item.Attempts {
		err = capture.AppendTerminal(journal, capture.Terminal{
			Producer: item.Producer, Attempt: scope.ID, ClockDomain: clock,
			StartNS: scope.Start, FinishNS: scope.Finish, Disposition: capture.Completed,
		})
		if err != nil {
			break
		}
	}
	closeErr = journal.Close()
	if err != nil {
		return err
	}
	return closeErr
}
