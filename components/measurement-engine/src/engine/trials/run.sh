#!/usr/bin/env bash
# Run one owner-supplied harness command and preserve its exit status.
set -eu
if [[ ${1:-} == -- ]]; then
    shift
elif [[ ${1:-} == -* ]]; then
    set --
fi
if [[ $# == 0 ]]; then
    printf '%s\n' 'usage: run.sh -- command [argument ...]' >&2
    exit 64
fi
exec systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- "$@"
