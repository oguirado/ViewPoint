package dockermanaged

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

func TestW0BridgeSettlesOwnedLinkDuringForeignNetworkChurn(t *testing.T) {
	peer := witnessVeth{Index: 18, Address: "02:00:00:00:00:01"}
	samples := make(chan []observedLink, 2)
	go func() {
		defer close(samples)
		samples <- []observedLink{
			{witnessVeth: peer},
			{witnessVeth: witnessVeth{Index: 19, Address: "02:00:00:00:00:02"}},
		}
		samples <- []observedLink{
			{witnessVeth: witnessVeth{Index: 20, Address: "02:00:00:00:00:03"}},
			{witnessVeth: witnessVeth{Index: peer.Index, Address: "02:00:00:00:00:04"}},
		}
	}()
	var seen []int
	got, err := settleNetwork(t.Context(), func(ctx context.Context) (witnessInventory, error) {
		select {
		case links, ok := <-samples:
			if !ok {
				t.Fatal("W0 sampled after the owned link disappeared")
			}
			s := witnessInventory{"endpoints": {}, "veths": {}, "netns": {}}
			addOwnedVeth(s, &peer, links)
			seen = append(seen, len(s["veths"]))
			return s, nil
		case <-ctx.Done():
			return nil, ctx.Err()
		}
	})
	if err != nil || len(got["veths"]) != 0 || len(seen) != 2 || seen[0] != 1 || seen[1] != 0 {
		t.Fatalf("settle result=%v samples=%v err=%v", got, seen, err)
	}
}

func TestW0NetworkSettleReportsTheRemainingEndpoint(t *testing.T) {
	ctx, cancel := context.WithCancel(t.Context())
	cid := strings.Repeat("a", 64)
	endpoint := []any{strings.Repeat("b", 64), cid, strings.Repeat("c", 64)}
	got, err := settleNetwork(ctx, func(context.Context) (witnessInventory, error) {
		cancel()
		return witnessInventory{"endpoints": {endpoint}, "veths": {}, "netns": {}}, nil
	})
	if err != nil || len(got["endpoints"]) != 1 {
		t.Fatalf("last endpoint was lost: %v, %v", got, err)
	}
	diff := &witnessResidualError{residuals: [][]any{{"endpoint", endpoint[0], endpoint[1], endpoint[2]}}}
	if !strings.Contains(diff.Error(), cid) || !strings.Contains(diff.Error(), "endpoint") {
		t.Fatalf("diagnostic omitted endpoint identity: %v", diff)
	}
}

func TestW0ScopeSelectsDockerSandboxMountByExactPath(t *testing.T) {
	const sandbox = "/var/run/docker/netns/target"
	const mountinfo = "101 1 0:4 net:[41] /run/docker/netns/other rw - nsfs nsfs rw\n" +
		"102 1 0:4 net:[42] /run/docker/netns/target rw - nsfs nsfs rw\n"
	if ns, err := findNetworkNamespace(mountinfo, sandbox); ns != "net:[42]" || err != nil {
		t.Fatalf("sandbox observation: %q, %v", ns, err)
	}
	if ns, err := findNetworkNamespace(mountinfo, sandbox+"2"); ns != "" || err != nil {
		t.Fatalf("foreign sandbox counted as target: %q, %v", ns, err)
	}
	if _, err := findNetworkNamespace(strings.ReplaceAll(mountinfo, "nsfs", "tmpfs"), sandbox); err == nil {
		t.Fatal("unexpected mount type was accepted")
	}
}

func TestW0NetworkSettleDoesNotMaskObservationFailure(t *testing.T) {
	probe := errors.New("endpoint lookup unavailable")
	_, err := settleNetwork(t.Context(), func(context.Context) (witnessInventory, error) {
		return nil, probe
	})
	if !errors.Is(err, probe) {
		t.Fatalf("probe failure was lost: %v", err)
	}
}

func TestW0HistoricalBridgeWithoutNetworkCustodyHolds(t *testing.T) {
	state := t.TempDir()
	if err := os.Mkdir(filepath.Join(state, "docker-capsule-evidence"), 0700); err != nil {
		t.Fatal(err)
	}
	cid := strings.Repeat("a", 64)
	r := dockercapsule.Reservation{ID: "lease", ReservationRequest: dockercapsule.ReservationRequest{
		AttemptID: strings.Repeat("b", 32), Generation: 1,
	}}
	o := &cleanupObservation{
		manager: &Manager{stateRoot: state},
		spec:    dockercapsule.RunSpec{NetworkPolicy: dockercapsule.NetworkBridge},
		binding: witnessBinding{AttemptID: r.AttemptID, ContainerName: "srf-dk-fixture",
			ContainerID: &cid, Generation: r.Generation, ReservationID: r.ID},
		before: witnessInventory{"networks": {}},
	}
	proof, err := o.VerifyCleanup(t.Context(), r)
	if proof != nil || !errors.Is(err, dockercapsule.ErrCleanupUnproven) ||
		!strings.Contains(err.Error(), "endpoint, veth or netns binding") {
		t.Fatalf("historical bridge without network custody: %v, %v", proof, err)
	}
	report, err := os.ReadFile(o.evidencePath(".w0-failure-final"))
	if err != nil || !strings.Contains(string(report), cid) {
		t.Fatalf("held diagnostic did not preserve the full ID: %s, %v", report, err)
	}
}
