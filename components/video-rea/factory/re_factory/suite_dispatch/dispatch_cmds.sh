#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only

# Source this file, then call dispatch_cmds launch_and_report 9<"$cmds_file".
# The callback takes one command and reports and returns its status. Dispatch
# visits every complete record and returns the last nonzero callback status.
dispatch_cmds() {
    if [[ $# -ne 1 || $1 == -* ]] || ! declare -F -- "$1" >/dev/null; then
        printf 'dispatch_cmds requires a launcher function\n' >&2
        return 2
    fi
    if ! { : <&9; } 2>/dev/null; then
        printf 'dispatch_cmds requires the command stream on FD 9\n' >&2
        return 2
    fi

    if [[ -d /dev/fd/9 ]]; then
        printf 'dispatch_cmds FD 9 refers to a directory\n' >&2
        return 2
    fi

    local command_record='' last_failure=0
    while LC_ALL=C IFS= read -r -d '' -u 9 command_record; do
        "$1" "$command_record" 9<&- </dev/null || last_failure=$?
    done
    if [[ -n $command_record ]]; then
        printf 'dispatch_cmds received a record without a NUL terminator\n' >&2
        return 2
    fi
    return "$last_failure"
}
