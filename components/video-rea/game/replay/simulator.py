# SPDX-License-Identifier: AGPL-3.0-only
"""Saturating Q16.16 fixture simulator with state-derived, guarded events."""
from dataclasses import asdict, dataclass, replace
from itertools import zip_longest

from factory.re_factory.kernel.profiles import sha256_strict
from game.fit.physics import MAX_Q, MIN_Q, PARAMETERS, saturate


@dataclass(frozen=True)
class State:
    tick: int
    x: int
    y: int
    vx: int
    vy: int
    grounded: bool
    inventory: int
    pickup_present: bool
    terminal: str | None


@dataclass(frozen=True)
class World:
    floor_y: int
    pickup: tuple[int, int]
    exit: tuple[int, int]
    hazard: tuple[int, int]


@dataclass(frozen=True)
class Action:
    drive: str
    jump: bool
    interact: bool


def _validate(state, world, physics):
    if (set(physics) != set(PARAMETERS)
            or any(type(value) is not int or not MIN_Q < value < MAX_Q
                   for value in physics.values())
            or not physics["gravity"] > 0 or not physics["run_speed"] > 0
            or not physics["jump_velocity"] < 0 or not physics["friction"] > 0):
        raise ValueError("identified fixed-step parameters required")
    if (type(state.tick) is not int or state.tick != 0
            or type(state.inventory) is not int or state.inventory < 0
            or type(state.grounded) is not bool or type(state.pickup_present) is not bool
            or state.terminal is not None or state.y > world.floor_y
            or state.grounded != (state.y == world.floor_y and state.vy == 0)
            or any(type(value) is not int or not MIN_Q <= value <= MAX_Q for value in (
                state.x, state.y, state.vx, state.vy, world.floor_y,
                *world.pickup, *world.exit, *world.hazard))
            or any(len(point) != 2 for point in (world.pickup, world.exit, world.hazard))):
        raise ValueError("invalid fixture reset")


def step(state, action, world, physics):
    """Advance one tick, keeping terminal state absorbing."""
    if (action.drive not in ("left", "right", "coast")
            or type(action.jump) is not bool or type(action.interact) is not bool):
        raise ValueError("invalid journal action")
    tick = state.tick + 1
    if state.terminal:
        return replace(state, tick=tick), []
    events = []
    if action.drive == "coast":
        vx = max(0, abs(state.vx) - physics["friction"]) * (-1 if state.vx < 0 else 1)
    else:
        vx = physics["run_speed"] * (-1 if action.drive == "left" else 1)
    vy = state.vy
    if action.jump and state.grounded:
        vy = physics["jump_velocity"]
        events.append("jump")
    vy = saturate(vy + physics["gravity"])
    y = min(world.floor_y, saturate(state.y + vy))
    grounded = y == world.floor_y
    if grounded and not state.grounded:
        events.append("land")
    x = saturate(state.x + vx)
    position = (x, y)
    inventory, present, terminal = state.inventory, state.pickup_present, None
    if position == world.hazard:
        terminal = "lose"
        events.append(terminal)
    else:
        if action.interact and present and position == world.pickup:
            inventory += 1
            present = False
            events.append("pickup")
        if action.interact and position == world.exit and inventory:
            terminal = "win"
            events.append(terminal)
    return State(tick, x, y, vx, 0 if grounded else vy, grounded, inventory, present, terminal), events


def replay(reset, actions, world, physics):
    """Bind the actual reset, journal and complete per-tick trace."""
    _validate(reset, world, physics)
    if not actions:
        raise ValueError("empty replay journal")
    state = reset
    states, events = [asdict(reset)], []
    for action in actions:
        state, emitted = step(state, action, world, physics)
        states.append(asdict(state))
        events.extend({"tick": state.tick, "kind": kind, "entity": "player"} for kind in emitted)
    reset_context = {"state": asdict(reset), "world": asdict(world)}
    reset_context["world"] = {key: list(value) if isinstance(value, tuple) else value
                              for key, value in reset_context["world"].items()}
    return {"reset_sha256": sha256_strict(reset_context).sha256,
            "actions_sha256": sha256_strict([asdict(action) for action in actions]).sha256,
            "states": states, "events": events,
            "state_digests": [sha256_strict(row).sha256 for row in states],
            "terminal": state.terminal}


def _event_groups(trace):
    """Group ordered events and locate the earliest tick affected by an ordering fault."""
    grouped = {}
    order_fault = None
    previous = 0
    state_count = len(trace["states"])
    for event in trace["events"]:
        tick = event.get("tick") if isinstance(event, dict) else None
        if type(tick) is not int:
            # An untyped tick has no established schedule position.
            affected = 0
        elif tick < max(previous, 1):
            # A backdated event invalidates coverage at its own tick. A
            # subsequent event can move that boundary earlier still.
            affected = min(max(tick, 0), state_count)
        elif tick >= state_count:
            affected = state_count
            previous = tick
        else:
            grouped.setdefault(tick, []).append(event)
            previous = tick
            continue
        order_fault = affected if order_fault is None else min(order_fault, affected)
    return grouped, order_fault


def first_divergence(reference, candidate):
    for key in ("reset_sha256", "actions_sha256"):
        if reference[key] != candidate[key]:
            return {"tick": 0, "field": key}
    reference_events, reference_fault = _event_groups(reference)
    candidate_events, candidate_fault = _event_groups(candidate)
    order_fault = min((tick for tick in (reference_fault, candidate_fault) if tick is not None), default=None)
    for index, (a, b) in enumerate(zip_longest(reference["states"], candidate["states"])):
        if order_fault is not None and index > order_fault:
            break
        if any(row is None or type(row.get("tick")) is not int or row["tick"] != index
               for row in (a, b)):
            return {"tick": index, "field": "tick_coverage"}
        if a != b:
            return {"tick": index, "field": "state"}
        for row, trace in ((a, reference), (b, candidate)):
            digests = trace["state_digests"]
            if index >= len(digests) or sha256_strict(row).sha256 != digests[index]:
                return {"tick": index, "field": "state_digest"}
        if reference["state_digests"][index] != candidate["state_digests"][index]:
            return {"tick": index, "field": "state_digest"}
        if index == order_fault:
            break
        if reference_events.get(index) != candidate_events.get(index):
            return {"tick": index, "field": "event"}
    if order_fault is not None:
        return {"tick": order_fault, "field": "event_order"}
    if len(reference["states"]) < 2 or any(len(trace["state_digests"]) != len(trace["states"])
                                          for trace in (reference, candidate)):
        return {"tick": 0, "field": "tick_coverage"}
    if (reference["terminal"] != candidate["terminal"]
            or any(trace["terminal"] != trace["states"][-1]["terminal"] for trace in (reference, candidate))):
        return {"tick": len(reference["states"]) - 1, "field": "terminal"}
    return None
