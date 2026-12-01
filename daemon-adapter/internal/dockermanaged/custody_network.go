package dockermanaged

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"metaviewer/daemon-adapter/internal/dockercapsule"
)

const networkSettleLimit = 2 * time.Second
const networkSettleInterval = 50 * time.Millisecond

var sandboxPath = regexp.MustCompile(`^/(?:var/)?run/docker/netns/[a-zA-Z0-9_-]+$`)
var netNamespace = regexp.MustCompile(`^net:\[[1-9][0-9]*\]$`)
var linkAddress = regexp.MustCompile(`^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$`)

type witnessNetwork struct {
	ContainerID string       `json:"container_id"`
	NetworkID   string       `json:"network_id,omitempty"`
	EndpointID  string       `json:"endpoint_id,omitempty"`
	Sandbox     string       `json:"sandbox"`
	Namespace   string       `json:"namespace"`
	HostNetNS   string       `json:"observer_netns"`
	HostMountNS string       `json:"observer_mountns"`
	Peer        *witnessVeth `json:"peer,omitempty"`
}

type witnessVeth struct {
	Index   uint64 `json:"ifindex"`
	Address string `json:"address"`
}

type observedLink struct {
	witnessVeth
	LinkIndex uint64 `json:"link_index"`
	Master    string `json:"master"`
}

var mountNamespace = regexp.MustCompile(`^mnt:\[[1-9][0-9]*\]$`)

func (n *witnessNetwork) valid(cid, policy string) bool {
	if n == nil || n.ContainerID != cid || !reHex64.MatchString(cid) ||
		!sandboxPath.MatchString(n.Sandbox) || !netNamespace.MatchString(n.Namespace) ||
		!netNamespace.MatchString(n.HostNetNS) || !mountNamespace.MatchString(n.HostMountNS) {
		return false
	}
	if policy == dockercapsule.NetworkNone {
		return n.NetworkID == "" && n.EndpointID == "" && n.Peer == nil
	}
	return policy == dockercapsule.NetworkBridge && reHex64.MatchString(n.NetworkID) &&
		reHex64.MatchString(n.EndpointID) && n.Peer != nil && n.Peer.Index > 1 &&
		linkAddress.MatchString(n.Peer.Address)
}

func (o *cleanupObservation) bindNetwork(ctx context.Context, b ContainerBinding, proof dockercapsule.KernelCapProof, insp *parsedDockerInspect) error {
	if insp.ID != b.CID || insp.PID != proof.PID || !insp.Running || !sandboxPath.MatchString(insp.sandboxKey) {
		return errors.New("W0 netns could not be bound to the running container")
	}
	if insp.hasNetworkRules {
		return errors.New("W0 iptables/nft ownership is unproven for a container with published ports or links")
	}
	n := &witnessNetwork{ContainerID: b.CID, Sandbox: insp.sandboxKey}
	hostNet, hostMount, err := observerNetworkNamespaces()
	if err != nil {
		return err
	}
	n.HostNetNS, n.HostMountNS = hostNet, hostMount
	ns, err := mountedNetworkNamespace(n.Sandbox)
	if err != nil || ns == "" {
		return errors.Join(fmt.Errorf("W0 netns mount %s is unobserved", n.Sandbox), err)
	}
	n.Namespace = ns
	if b.networkPolicy == dockercapsule.NetworkBridge {
		var endpoint struct{ NetworkID, EndpointID string }
		if err := json.Unmarshal(insp.networks["bridge"], &endpoint); err != nil ||
			!reHex64.MatchString(endpoint.NetworkID) || !reHex64.MatchString(endpoint.EndpointID) {
			return errors.Join(errors.New("W0 Docker bridge endpoint identity is missing or invalid"), err)
		}
		n.NetworkID, n.EndpointID = endpoint.NetworkID, endpoint.EndpointID
		actual, err := o.bridgeEndpoint(ctx, n)
		if err != nil || actual != n.EndpointID {
			return errors.Join(fmt.Errorf("W0 bridge endpoint %s differs from the exact container lookup", n.EndpointID), err)
		}
		// Read the bridge peer index from inside the exact, already capped capsule.
		// The fixed probe uses the same non-root identity as the workload.
		raw, stderr, err := o.manager.runCLI(ctx, "exec", "--user", "10001:10001", b.CID, "/bin/cat",
			"/sys/class/net/eth0/iflink", "/sys/class/net/eth0/ifindex")
		if err != nil {
			return fmt.Errorf("W0 veth peer probe: %w (stderr %q)", err, strings.TrimSpace(string(stderr)))
		}
		pair := strings.Fields(string(raw))
		if len(pair) != 2 {
			return errors.New("W0 veth peer probe omitted interface indices")
		}
		peer, peerErr := strconv.ParseUint(pair[0], 10, 64)
		guest, guestErr := strconv.ParseUint(pair[1], 10, 64)
		if peerErr != nil || guestErr != nil || peer <= 1 || guest <= 1 {
			return errors.New("W0 veth peer probe returned invalid interface indices")
		}
		links, err := hostVeths(ctx)
		if err != nil {
			return err
		}
		for _, link := range links {
			if link.Index == peer && link.LinkIndex == guest && link.Master != "" {
				n.Peer = &link.witnessVeth
				break
			}
		}
	}
	pid, err := o.manager.pidObserver(proof.PID)
	if err != nil || pid == nil || *pid != b.NativePID || !n.valid(b.CID, b.networkPolicy) {
		return errors.Join(errors.New("W0 network binding lost its PID or veth identity"), err)
	}
	o.network = n
	o.owned = append(o.owned, []any{"netns", n.Sandbox, n.Namespace})
	if n.Peer != nil {
		o.owned = append(o.owned, []any{"endpoint", n.NetworkID, n.ContainerID, n.EndpointID},
			[]any{"veth", n.Peer.Index, n.Peer.Address})
	}
	return nil
}

func (o *cleanupObservation) bridgeEndpoint(ctx context.Context, n *witnessNetwork) (string, error) {
	format := fmt.Sprintf(`{{json (index .Containers %q)}}`, n.ContainerID)
	out, stderr, err := o.manager.runCLI(ctx, "network", "inspect", "--format", format, n.NetworkID)
	if err != nil {
		return "", fmt.Errorf("W0 endpoint lookup for %s on %s: %w (stderr %q)",
			n.ContainerID, n.NetworkID, err, strings.TrimSpace(string(stderr)))
	}
	var endpoint *struct {
		Name, EndpointID                     *string
		MacAddress, IPv4Address, IPv6Address string
	}
	if err := json.Unmarshal(out, &endpoint); err != nil {
		return "", fmt.Errorf("W0 endpoint lookup for %s: %w", n.ContainerID, err)
	}
	if endpoint == nil {
		return "", nil
	}
	if endpoint.Name == nil || endpoint.EndpointID == nil {
		return "", fmt.Errorf("W0 endpoint lookup for %s omitted its name or endpoint ID", n.ContainerID)
	}
	if *endpoint.Name == "" && *endpoint.EndpointID == "" &&
		endpoint.MacAddress == "" && endpoint.IPv4Address == "" && endpoint.IPv6Address == "" {
		return "", nil
	}
	if *endpoint.Name != o.binding.ContainerName || !reHex64.MatchString(*endpoint.EndpointID) {
		return "", fmt.Errorf("W0 endpoint lookup for %s returned name %q and endpoint %q",
			n.ContainerID, *endpoint.Name, *endpoint.EndpointID)
	}
	return *endpoint.EndpointID, nil
}

func mountedNetworkNamespace(sandbox string) (string, error) {
	raw, err := os.ReadFile("/proc/self/mountinfo")
	if err != nil {
		return "", fmt.Errorf("W0 netns mount inventory: %w", err)
	}
	return findNetworkNamespace(string(raw), sandbox)
}

func observerNetworkNamespaces() (netns, mountns string, err error) {
	netns, netErr := os.Readlink("/proc/self/ns/net")
	mountns, mountErr := os.Readlink("/proc/self/ns/mnt")
	if netErr != nil || mountErr != nil || !netNamespace.MatchString(netns) || !mountNamespace.MatchString(mountns) {
		return "", "", errors.Join(errors.New("W0 network observer namespaces unavailable"), netErr, mountErr)
	}
	return netns, mountns, nil
}

func findNetworkNamespace(mountinfo, sandbox string) (string, error) {
	target := strings.TrimPrefix(sandbox, "/var")
	var namespace string
	for _, line := range strings.Split(mountinfo, "\n") {
		left, right, ok := strings.Cut(line, " - ")
		fields := strings.Fields(left)
		if len(fields) < 6 || filepath.Clean(fields[4]) != target {
			continue
		}
		if !ok || namespace != "" || !strings.HasPrefix(right, "nsfs ") || !netNamespace.MatchString(fields[3]) {
			return "", fmt.Errorf("W0 netns mount %s has unexpected identity", target)
		}
		namespace = fields[3]
	}
	return namespace, nil
}

func hostVeths(ctx context.Context) ([]observedLink, error) {
	cmd := exec.CommandContext(ctx, "/usr/sbin/ip", "-j", "link", "show", "type", "veth")
	cmd.Env = []string{"PATH=/usr/sbin:/usr/bin:/bin"}
	out := &cappedBuffer{limit: 1 << 20}
	cmd.Stdout = out
	err := cmd.Run()
	if err != nil || out.overflow {
		return nil, errors.Join(errors.New("W0 veth inventory unavailable"), err)
	}
	var links []observedLink
	if err := json.Unmarshal(out.buf.Bytes(), &links); err != nil || links == nil {
		return nil, errors.Join(errors.New("W0 veth inventory malformed"), err)
	}
	return links, nil
}

func (o *cleanupObservation) observeNetwork(ctx context.Context) (witnessInventory, error) {
	n := o.network
	s := witnessInventory{"endpoints": {}, "veths": {}, "netns": {}}
	netns, mountns, err := observerNetworkNamespaces()
	if err != nil || netns != n.HostNetNS || mountns != n.HostMountNS {
		return s, errors.Join(errors.New("W0 network observer namespaces differ from the running binding"), err)
	}
	if n.Peer != nil {
		endpoint, err := o.bridgeEndpoint(ctx, n)
		if err != nil {
			return s, err
		}
		if endpoint != "" {
			s["endpoints"] = append(s["endpoints"], []any{n.NetworkID, n.ContainerID, endpoint})
		}
		links, err := hostVeths(ctx)
		if err != nil {
			return s, err
		}
		addOwnedVeth(s, n.Peer, links)
	}
	ns, err := mountedNetworkNamespace(n.Sandbox)
	if err == nil && ns != "" {
		s["netns"] = append(s["netns"], []any{n.Sandbox, ns})
	}
	return s, err
}

func addOwnedVeth(s witnessInventory, peer *witnessVeth, links []observedLink) {
	for _, link := range links {
		if link.witnessVeth == *peer {
			s["veths"] = append(s["veths"], []any{link.Index, link.Address})
		}
	}
}

func settleNetwork(ctx context.Context, observe func(context.Context) (witnessInventory, error)) (witnessInventory, error) {
	ctx, cancel := context.WithTimeout(ctx, networkSettleLimit)
	defer cancel()
	ticker := time.NewTicker(networkSettleInterval)
	defer ticker.Stop()
	var last witnessInventory
	for {
		current, err := observe(ctx)
		if err != nil {
			if last != nil {
				return last, fmt.Errorf("W0 network settle interrupted with last observed rows %v: %w", last, err)
			}
			return current, err
		}
		last = current
		if len(current["endpoints"])+len(current["veths"])+len(current["netns"]) == 0 {
			return current, nil
		}
		select {
		case <-ctx.Done():
			return last, nil // Reconcile the recorded residuals to produce a held verdict.
		case <-ticker.C:
		}
	}
}
