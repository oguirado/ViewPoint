// SPDX-License-Identifier: AGPL-3.0-only
#define _POSIX_C_SOURCE 200809L
#include "recorder.h"

#ifndef VP_PROBE_COMPILED_OUT

#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdlib.h>
#include <time.h>

_Static_assert(sizeof(size_t) == 8 && ATOMIC_LONG_LOCK_FREE == 2 &&
               ATOMIC_LLONG_LOCK_FREE == 2 && ATOMIC_BOOL_LOCK_FREE == 2,
               "the recorder requires lock-free native 64-bit atomics");

struct vp_probe_producer {
    pthread_t owner;
    size_t mask;
    uint64_t active;
    vp_probe_counts counts;
    _Atomic uint64_t foreign;
    _Atomic bool stopped;
    _Atomic uint64_t head;
    _Atomic uint64_t tail;
    vp_probe_event events[];
};

int vp_probe_compiled_in(void)
{
    return 1;
}

vp_probe_producer *vp_probe_create(size_t capacity)
{
    if (capacity < 2 || (capacity & (capacity - 1)) != 0 ||
        capacity > (SIZE_MAX - sizeof(vp_probe_producer)) / sizeof(vp_probe_event))
        return NULL;
    vp_probe_producer *producer = calloc(1, sizeof(*producer) + capacity * sizeof(vp_probe_event));
    if (producer != NULL) {
        producer->owner = pthread_self();
        producer->mask = capacity - 1;
        atomic_init(&producer->foreign, 0);
        atomic_init(&producer->stopped, false);
        atomic_init(&producer->head, 0);
        atomic_init(&producer->tail, 0);
    }
    return producer;
}

static bool owned_and_running(vp_probe_producer *producer)
{
    if (atomic_load_explicit(&producer->stopped, memory_order_relaxed))
        return false;
    if (!pthread_equal(producer->owner, pthread_self())) {
        atomic_fetch_add_explicit(&producer->foreign, 1, memory_order_relaxed);
        return false;
    }
    return true;
}

static uint64_t record(vp_probe_producer *producer, uint64_t reference, unsigned boundary)
{
    uint64_t head = atomic_load_explicit(&producer->head, memory_order_relaxed);
    uint64_t tail = atomic_load_explicit(&producer->tail, memory_order_acquire);
    if (head - tail > producer->mask) {
        ++producer->counts.ring_drops;
        return 0;
    }

    struct timespec clock;
    if (clock_gettime(CLOCK_MONOTONIC, &clock) != 0) {
        ++producer->counts.invalid_drops;
        return 0;
    }
    uint64_t sequence = head + 1;
    producer->events[head & producer->mask] = (vp_probe_event){
        .timestamp_ns = (uint64_t)clock.tv_sec * UINT64_C(1000000000) + (uint64_t)clock.tv_nsec,
        .sequence = sequence,
        .reference = reference ? reference : sequence,
        .boundary = boundary,
    };
    atomic_store_explicit(&producer->head, sequence, memory_order_release);
    return sequence;
}

uint64_t vp_probe_begin(vp_probe_producer *producer)
{
    if (producer == NULL || !owned_and_running(producer))
        return 0;
    ++producer->counts.calls;
    if (producer->active != 0) {
        ++producer->counts.invalid_drops;
        return 0;
    }
    producer->active = record(producer, 0, VP_PROBE_OBSERVE);
    return producer->active;
}

int vp_probe_end(vp_probe_producer *producer, uint64_t reference, unsigned boundary)
{
    if (producer == NULL || !owned_and_running(producer))
        return 0;
    ++producer->counts.calls;
    if (reference == 0 || reference != producer->active ||
        (boundary != VP_PROBE_RECEIPT && boundary != VP_PROBE_REFUSE)) {
        ++producer->counts.invalid_drops;
        return 0;
    }
    producer->active = 0;
    if (record(producer, reference, boundary) == 0) {
        ++producer->counts.unclosed_scopes;
        return 0;
    }
    ++producer->counts.complete_scopes;
    return 1;
}

int vp_probe_stop(vp_probe_producer *producer)
{
    if (producer == NULL || !owned_and_running(producer))
        return 0;
    producer->counts.admitted = atomic_load_explicit(&producer->head, memory_order_relaxed);
    producer->counts.unclosed_scopes += producer->active != 0;
    atomic_store_explicit(&producer->stopped, true, memory_order_release);
    return 1;
}

size_t vp_probe_read(vp_probe_producer *producer, vp_probe_event *events, size_t capacity)
{
    if (producer == NULL || events == NULL || capacity == 0)
        return 0;
    uint64_t tail = atomic_load_explicit(&producer->tail, memory_order_relaxed);
    uint64_t head = atomic_load_explicit(&producer->head, memory_order_acquire);
    size_t count = head - tail;
    if (count > capacity)
        count = capacity;
    for (size_t i = 0; i < count; ++i)
        events[i] = producer->events[(tail + i) & producer->mask];
    atomic_store_explicit(&producer->tail, tail + count, memory_order_release);
    return count;
}

int vp_probe_account(vp_probe_producer *producer, vp_probe_counts *counts)
{
    if (producer == NULL || counts == NULL ||
        !atomic_load_explicit(&producer->stopped, memory_order_acquire))
        return 0;
    *counts = producer->counts;
    counts->unregistered_drops = atomic_load_explicit(&producer->foreign, memory_order_relaxed);
    counts->calls += counts->unregistered_drops;
    return 1;
}

void vp_probe_destroy(vp_probe_producer *producer)
{
    free(producer);
}

#else

int vp_probe_compiled_in(void) { return 0; }
vp_probe_producer *vp_probe_create(size_t capacity) { (void)capacity; return NULL; }
uint64_t vp_probe_begin(vp_probe_producer *producer) { (void)producer; return 0; }

int vp_probe_end(vp_probe_producer *producer, uint64_t reference, unsigned boundary)
{
    (void)producer;
    (void)reference;
    (void)boundary;
    return 0;
}

int vp_probe_stop(vp_probe_producer *producer) { (void)producer; return 0; }

size_t vp_probe_read(vp_probe_producer *producer, vp_probe_event *events, size_t capacity)
{
    (void)producer;
    (void)events;
    (void)capacity;
    return 0;
}

int vp_probe_account(vp_probe_producer *producer, vp_probe_counts *counts)
{
    (void)producer;
    (void)counts;
    return 0;
}

void vp_probe_destroy(vp_probe_producer *producer) { (void)producer; }

#endif
