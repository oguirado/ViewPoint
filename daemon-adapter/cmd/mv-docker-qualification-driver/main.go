// mv-docker-qualification-driver executes one U13 qualification case.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strconv"
	"time"

	"metaviewer/daemon-adapter/internal/dockermanaged"
)

func main() {
	child := len(os.Args) == 2 && os.Args[1] == "--crash-child"
	if !child && len(os.Args) != 1 {
		fmt.Fprintln(os.Stderr, "invoke this driver through the U13 qualification harness")
		os.Exit(2)
	}
	var req dockermanaged.QualificationRequest
	decoder := json.NewDecoder(io.LimitReader(os.Stdin, 16384))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&req); err != nil || decoder.Decode(new(any)) != io.EOF {
		fmt.Fprintln(os.Stderr, "invalid U13 case request")
		os.Exit(2)
	}
	get := func(name string) string { return os.Getenv("MV_U13_" + name) }
	pids, err := strconv.ParseUint(get("PID_BUDGET"), 10, 64)
	if err != nil || (get("MODE") != "offline" && get("MODE") != "live") ||
		(get("MODE") == "offline") != (get("FAKE_STATE") != "") {
		fmt.Fprintln(os.Stderr, "explicit qualification mode and PID budget are required")
		os.Exit(2)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 165*time.Second)
	defer cancel()
	cfg := dockermanaged.QualificationConfig{
		Root: get("ROOT"), MeasurementRoot: get("MEASUREMENT_ROOT"), Docker: get("DOCKER"), Image: get("IMAGE"), VolumeImage: get("VOLUME_IMAGE"),
		EgressURL: get("EGRESS_URL"), Witness: get("WITNESS"), LedgerScript: get("LEDGER_SCRIPT"), LedgerRoot: get("LEDGER_ROOT"), PIDBudget: pids,
		OfflineTelemetry: get("OFFLINE_TELEMETRY"), FakeState: get("FAKE_STATE"),
	}
	report := dockermanaged.RunQualificationCase(ctx, cfg, req, child)
	if err := json.NewEncoder(os.Stdout).Encode(report); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
