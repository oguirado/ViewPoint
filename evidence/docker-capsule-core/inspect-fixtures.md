# Docker inspect fixtures

The saved inspect inputs in
`daemon-adapter/internal/dockermanaged/testdata/docker-inspect/` use an
allowlisted projection of the Docker response. The projection substitutes
synthetic identifiers, argv, labels, addresses, paths and process IDs. The
running and stopped inputs cover bounded memory, swap and PID caps,
read-only root, capability drops and mount write permissions.

The missing, zero and unlimited fixtures exercise refusal when the
daemon response does not prove a bounded configuration. Tests replay
the saved inputs offline and compare normalized output to the golden
fixtures.
