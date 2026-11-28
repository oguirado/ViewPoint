#!/usr/bin/env bash
# Build the selected guest PID1 broker without executing the result.
# Verify the Rewind binary against rewind_runtime/config.py before registration.
set -euo pipefail

binary=guest-command-broker
features=()
mode=${1:-}
if [[ $mode == --rewind || $mode == --rewind-remapped ]]; then
    binary=rewind-command-broker
    features=(--features rewind-profile)
    shift
fi
if [[ $# != 1 || $1 == -* ]]; then
    printf 'Usage: %s [--rewind|--rewind-remapped] TARGET_DIR\n' "${0##*/}" >&2
    exit 2
fi

broker_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
target=aarch64-unknown-linux-gnu
# Rust embeds dependency and toolchain source paths in the release binary.
cargo_home=$(realpath -e -- "${CARGO_HOME:-$HOME/.cargo}")
rustup_home=$(realpath -e -- "${RUSTUP_HOME:-$HOME/.rustup}")
target_dir=$1
rustflags=(-C target-feature=+crt-static -C relocation-model=static)
rust_env=(-u CARGO_ENCODED_RUSTFLAGS "RUSTFLAGS=${rustflags[*]}")
if [[ $mode == --rewind-remapped ]]; then
    # Keep the review candidate separate from the currently pinned release.
    target_dir=$target_dir/remapped
    if [[ $cargo_home$rustup_home$broker_dir == *$'\x1f'* ]]; then
        printf 'Build source paths cannot contain the Cargo flag separator.\n' >&2
        exit 2
    fi
    rustflags+=("--remap-path-prefix=$cargo_home=/mv-build/cargo"
                "--remap-path-prefix=$rustup_home=/mv-build/rustup"
                "--remap-path-prefix=$broker_dir=/mv-build/broker")
    encoded=$(IFS=$'\x1f'; printf '%s' "${rustflags[*]}")
    rust_env=(-u RUSTFLAGS "CARGO_ENCODED_RUSTFLAGS=$encoded")
fi
env "${rust_env[@]}" \
    CARGO_HOME="$cargo_home" RUSTUP_HOME="$rustup_home" \
    cargo build --offline --locked --release --manifest-path "$broker_dir/Cargo.toml" \
    --target-dir "$target_dir" --target "$target" "${features[@]}" --bin "$binary"

# Cargo may hard-link the output to its cache. Local registration requires a
# protected, single-link asset, so publish an independent copy.
broker="$target_dir/$target/release/$binary"
staged=$(mktemp -- "$broker.XXXXXXXX")
trap 'rm -f -- "$staged"' EXIT
install -m 0755 -- "$broker" "$staged"
mv -fT -- "$staged" "$broker"
