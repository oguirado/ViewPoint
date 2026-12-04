"""Reopenable deterministic duration records for TAIL qualification."""

from itertools import accumulate

from engine.observation.stages import Coordinate, Tick
from engine.observation.tail_metrics import (
    TailDesign, TailEvent, TailGroup, TailSlot, TailWindow, WorkerTime,
)


PRODUCER = "fixture-observer"
SCHEMA = "observation.tail-fixture.v1"
CLOCK = "fixture-boot/time-namespace"
WORKER = "worker-generation-4"


def duration_fixture(durations=(8, 8, 2, 2), *, arm="A"):
    group = TailGroup("block", arm, f"lease-{arm}", "decode", "full")
    ticks = tuple(Tick(CLOCK, ns) for ns in accumulate(durations, initial=0))
    slots = tuple(TailSlot(f"slot-{i}", WORKER, "visible", i) for i in range(len(durations)))
    windows = tuple(TailWindow(f"window-{i}", (a.occurrence, b.occurrence))
                    for i, (a, b) in enumerate(zip(slots, slots[1:])))
    design = TailDesign(group, PRODUCER, SCHEMA, ticks[0], ticks[-1], (WORKER,), slots,
                        windows, 5, ((WORKER, ticks[0], ticks[-1]),))
    events = tuple(TailEvent(group, PRODUCER, slot.occurrence, slot.worker, slot.segment,
                             slot.sequence, Coordinate("b" * 64, i + 1), start, end)
                   for i, (slot, start, end) in enumerate(zip(slots, ticks, ticks[1:])))
    availability = (WorkerTime(WORKER, ticks[0], ticks[-1], Coordinate("c" * 64, 1)),)
    return design, events, availability


def native_row(event):
    return dict(schema=SCHEMA, block=event.group.block, arm=event.group.arm, lease=event.group.lease,
                stage=event.group.stage, extent=event.group.extent, producer=event.producer,
                occurrence=event.occurrence, worker=event.worker, segment=event.segment,
                sequence=event.sequence, clock=event.start.clock, start_ns=event.start.ns,
                end_ns=event.end.ns)


def decode(row, coordinate):
    group = TailGroup(*(row[key] for key in ("block", "arm", "lease", "stage", "extent")))
    return TailEvent(group, row["producer"], row["occurrence"], row["worker"], row["segment"],
                     row["sequence"], coordinate, Tick(row["clock"], row["start_ns"]),
                     Tick(row["clock"], row["end_ns"]))
