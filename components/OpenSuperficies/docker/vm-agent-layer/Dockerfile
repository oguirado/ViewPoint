# Full local Docker image ID, without the sha256: prefix, for the classic builder.
FROM 164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37 AS patch
USER 0:0
COPY AGENT.sha256 BASE.sha256 MANIFEST.sha256 patch.sh srf-guest-agent /tmp/agent-layer/
RUN mkdir /out && sh /tmp/agent-layer/patch.sh /usr/local/share/srf-vm /out

FROM 164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37
COPY --from=patch /out/root.raw /out/MANIFEST.sha256 /usr/local/share/srf-vm/
