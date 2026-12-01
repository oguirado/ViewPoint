// SPDX-License-Identifier: AGPL-3.0-only
#ifndef VP_TELEMETRY_RECORDER_H
#define VP_TELEMETRY_RECORDER_H

#include <stddef.h>
#include <stdint.h>

typedef struct vp_probe_producer vp_probe_producer;

enum vp_probe_boundary {
    VP_PROBE_OBSERVE,
    VP_PROBE_RECEIPT,
    VP_PROBE_REFUSE,
};

typedef struct {
    uint64_t timestamp_ns;
    uint64_t sequence;
    uint64_t reference;
    uint32_t boundary;
} vp_probe_event;

typedef struct {
    uint64_t calls;
    uint64_t admitted;
    uint64_t ring_drops;
    uint64_t unregistered_drops;
    uint64_t invalid_drops;
    uint64_t complete_scopes;
    uint64_t unclosed_scopes;
} vp_probe_counts;

/*
 * Each producer has one owning thread, one consumer, and at most one open
 * observation. Create and stop on the owning thread. A NULL handle is the
 * dormant fast path. Stop calls before reading counts and destroying the handle.
 * A dropped close retires the active scope and counts it as unclosed.
 * Stop adds any remaining open scope to the unclosed count.
 */
int vp_probe_compiled_in(void);
vp_probe_producer *vp_probe_create(size_t capacity);
uint64_t vp_probe_begin(vp_probe_producer *producer);
int vp_probe_end(vp_probe_producer *producer, uint64_t reference, unsigned boundary);
int vp_probe_stop(vp_probe_producer *producer);
size_t vp_probe_read(vp_probe_producer *producer, vp_probe_event *events, size_t capacity);
int vp_probe_account(vp_probe_producer *producer, vp_probe_counts *counts);
void vp_probe_destroy(vp_probe_producer *producer);

#endif
