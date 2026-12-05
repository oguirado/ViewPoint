ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ARG DEB_ARCH

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

RUN --mount=type=bind,source=packages,target=/packages,ro \
    set -eu; \
    test "$(dpkg --print-architecture)" = "$DEB_ARCH"; \
    cd /packages; \
    sha256sum --strict -c base-status.sha256; \
    sha256sum --strict -c SHA256SUMS; \
    apt-get --no-download --no-install-recommends --no-remove \
        -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- \
        -o Dir::Log::Terminal=/dev/null -o Dir::Log::History=/dev/null \
        -y install /packages/*.deb; \
    while read -r name version; do \
        test "$(dpkg-query -W -f='${Version}' "$name")" = "$version"; \
    done < versions; \
    rm -f /var/log/dpkg.log /var/log/alternatives.log; \
    rm -rf /var/lib/apt/lists/*
