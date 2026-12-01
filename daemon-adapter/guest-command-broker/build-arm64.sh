#!/usr/bin/env bash
# Build the selected guest PID1 broker without executing the result.
# Verify the Rewind binary against rewind_runtime/config.py before registration.
set -euo pipefail

binary=guest-command-broker
features=()
if [[ ${1:-} == --rewind ]]; then
    binary=rewind-command-broker
    features=(--features rewind-profile)
    shift
fi
if [[ $# != 1 || $1 == -* ]]; then
    printf 'Usage: %s [--rewind] TARGET_DIR\n' "${0##*/}" >&2
    exit 2
fi

broker_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
target=aarch64-unknown-linux-gnu
# Rust embeds dependency and toolchain source paths in the release binary.
cargo_home=$(realpath -e -- "${CARGO_HOME:-$HOME/.cargo}")
rustup_home=$(realpath -e -- "${RUSTUP_HOME:-$HOME/.rustup}")
env -u CARGO_ENCODED_RUSTFLAGS \
    CARGO_HOME="$cargo_home" RUSTUP_HOME="$rustup_home" \
    RUSTFLAGS='-C target-feature=+crt-static -C relocation-model=static' \
    cargo build --offline --locked --release --manifest-path "$broker_dir/Cargo.toml" \
    --target-dir "$1" --target "$target" "${features[@]}" --bin "$binary"

# Cargo may hard-link the output to its cache. Local registration requires a
# protected, single-link asset, so publish an independent copy.
broker="$1/$target/release/$binary"
staged=$(mktemp -- "$broker.XXXXXXXX")
trap 'rm -f -- "$staged"' EXIT
install -m 0755 -- "$broker" "$staged"
mv -fT -- "$staged" "$broker"
