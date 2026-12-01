"""Computer-use entry point for ViewPoint's authenticated capsule owners."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
import threading
import time
import uuid

from .capture_binding import CaptureBindingCapsule


@dataclass(frozen=True)
class ViewPointSettings:
    browser_readiness: bool = False
    warm_bridge: bool = False

    def __post_init__(self):
        if type(self.browser_readiness) is not bool or type(self.warm_bridge) is not bool:
            raise ValueError("ViewPoint opt-ins must be booleans")

    @classmethod
    def from_environment(cls):
        def enabled(name):
            value = os.environ.get(name, "0")
            if value not in ("0", "1"):
                raise ValueError(f"{name} must be 0 or 1")
            return value == "1"

        return cls(browser_readiness=enabled("MV_WENDER_READINESS"),
                   warm_bridge=enabled("MV_WENDER_WARM_BRIDGE"))


class ViewPointScopeError(ValueError):
    """The capsule owner's episode grant is missing, mismatched, or fenced."""


class ViewPointEpisode:
    """Bind one run to the exact capsule, seat and domain authenticated by its owner.

    The owner must enforce capture and input authority on the capsule itself
    and call fence on revocation or stop before teardown. The optional browser
    owner callback takes a fresh action token and an absolute deadline and
    returns (CDP transport, session id, binding name). It must reserve event
    consumption for this episode and enforce the supplied deadline at the
    transport. A late callback cannot grant evidence or authorize input.
    An owner may supply a private LV-TAP binding for request-bound captures and
    independent Core readback. Its capture and dispatch calls must honor revocation.
    """

    _binding_lock = threading.Lock()
    _active_capsules = {}

    def __init__(self, capsule, *, seat_id, trust_domain, settings=None, arm_readiness=None,
                 capture_binding=None):
        self._settings = ViewPointSettings.from_environment() if settings is None else settings
        if not isinstance(self._settings, ViewPointSettings):
            raise TypeError("ViewPointSettings required")
        if not all(isinstance(value, str) and value.strip() for value in (seat_id, trust_domain)):
            raise ViewPointScopeError("ViewPoint requires an authenticated seat and trust domain")
        self._binding = (capsule, seat_id, trust_domain)
        self._arm_readiness = arm_readiness
        self._capture_binding = capture_binding
        self._owner_pid = os.getpid()
        self._lock = threading.Lock()
        self._wake = threading.Condition()
        self._fenced = threading.Event()
        self._started = False
        self._warm = None

    def _check_owner(self):
        if os.getpid() != self._owner_pid:
            raise ViewPointScopeError("ViewPoint episode belongs to another process")

    def _check_active(self):
        self._check_owner()
        if self._fenced.is_set():
            raise ViewPointScopeError("ViewPoint episode is fenced")

    @contextmanager
    def _activate(self, capsule, seat_id, trust_domain):
        self._check_active()
        claimed = False
        key = id(capsule)
        try:
            with self._lock, self._binding_lock:
                self._check_active()
                bound_capsule, bound_seat, bound_domain = self._binding
                if capsule is not bound_capsule or seat_id != bound_seat or trust_domain != bound_domain:
                    raise ViewPointScopeError("ViewPoint capsule, seat, or trust domain mismatch")
                if self._started or key in self._active_capsules:
                    raise ViewPointScopeError("ViewPoint episode is used or the capsule already has an active episode")
                claimed = True
                self._started = True
                self._active_capsules[key] = self
            yield
        finally:
            if claimed:
                try:
                    self.fence()
                finally:
                    with self._binding_lock:
                        if self._active_capsules.get(key) is self:
                            del self._active_capsules[key]

    def fence(self):
        """Revoke the episode and drain its warm child."""
        self._check_owner()
        with self._wake:
            self._fenced.set()
            self._wake.notify_all()
        with self._lock:
            if self._warm is not None:
                self._warm.fence()
                self._warm = None

    def stop(self, stop_capsule):
        """Drain the episode before the owner tears down the capsule."""
        self.fence()
        stop_capsule()


class _ReadinessCapsule:
    """Observe readiness alongside the existing capsule dispatch and fresh readback."""

    _EVENT = "Runtime.bindingCalled"

    def __init__(self, capsule, episode, clock, max_ms, after_timeout_ms):
        self._capsule = capsule
        self._episode = episode
        self._clock = clock
        self._deadline = clock() + max_ms / 1000
        self._window = after_timeout_ms / 1000
        self._browser = None
        self._pending = None
        self._inflight = None
        self._abandoned = False
        self.counts = {"signalled": 0, "deadline_expired": 0, "errors": {}}

    def __getattr__(self, name):
        return getattr(self._capsule, name)

    @property
    def timeout(self):
        return self._capsule.timeout

    @timeout.setter
    def timeout(self, value):
        self._capsule.timeout = value

    def _advisory_deadlines(self):
        now = self._clock()
        # Reserve episode time for admitted dispatch and independent readback.
        budget = max(0, min(self._window, (self._deadline - now) / 2))
        return now + budget, time.monotonic() + budget

    def _remaining(self, deadlines):
        deadline, limit = deadlines
        return min(deadline - self._clock(), limit - time.monotonic())

    def _bounded(self, deadlines, callback):
        """Return a transport reply only if it arrived within both clocks."""
        deadline, limit = deadlines
        reply = []
        wake = self._episode._wake

        def run():
            try:
                self._episode._check_active()
                if self._remaining(deadlines) <= 0:
                    raise TimeoutError("readiness window exhausted")
                result = callback()
                error = None
            except Exception as exc:
                result, error = None, exc
            reply.append((self._clock(), time.monotonic(), result, error))
            with wake:
                wake.notify_all()

        with wake:
            self._episode._check_active()
            if self._inflight is not None and not self._inflight:
                raise TimeoutError("earlier readiness callback is still running")
            if self._remaining(deadlines) <= 0:
                raise TimeoutError("readiness window exhausted")
            threading.Thread(target=run, daemon=True, name="viewpoint-readiness").start()
            self._inflight = reply
            while not reply:
                self._episode._check_active()
                remaining = self._remaining(deadlines)
                if remaining <= 0:
                    raise TimeoutError("readiness callback exceeded its deadline")
                wake.wait(remaining)
            self._episode._check_active()
        completed, completed_real, result, error = reply[0]
        self._inflight = None
        if completed > deadline or completed_real > limit:
            raise TimeoutError("readiness callback exceeded its deadline")
        if error is not None:
            raise error
        return result

    def _record_error(self, stage, exc):
        self._episode._check_active()
        if isinstance(exc, TimeoutError):
            self.counts["deadline_expired"] += 1
        key = f"{stage}:{type(exc).__name__}"
        self.counts["errors"][key] = self.counts["errors"].get(key, 0) + 1

    def input(self, action):
        self._episode._check_active()
        self._pending = None
        if not self._abandoned:
            token = uuid.uuid4().hex
            deadlines = self._advisory_deadlines()
            try:
                arm = self._episode._arm_readiness
                if not callable(arm):
                    raise ValueError("owned browser binding unavailable")
                cdp, session, binding = self._bounded(deadlines, lambda: arm(token, deadlines[0]))
                if (not callable(getattr(cdp, "wait_event", None))
                        or not all(isinstance(value, str) and value for value in (session, binding))):
                    raise ValueError("invalid owned browser binding")
                if self._browser is None:
                    self._browser = (cdp, session)
                elif cdp is not self._browser[0] or session != self._browser[1]:
                    self._abandoned = True
                    raise ValueError("owned browser session changed")
                self._pending = (cdp, session, binding, token, deadlines)
            except Exception as exc:
                self._record_error("setup", exc)
        self._episode._check_active()
        return self._capsule.input(action)

    def _wait(self, cdp, session, binding, token, deadlines):
        from wender.perceive.cdp_pipe import CdpError

        def wait_for_signal():
            while (remaining := self._remaining(deadlines)) > 0:
                self._episode._check_active()
                # Leave time for the transport to return its own timeout
                # before the watchdog expires, within the same step budget.
                timeout = remaining - min(0.005, remaining / 4)
                try:
                    event = cdp.wait_event(self._EVENT, session_id=session, timeout=timeout)
                except CdpError as exc:
                    if str(exc) == f"timeout waiting for event {self._EVENT}":
                        return False
                    raise
                params = event.get("params") if isinstance(event, dict) else None
                if not isinstance(params, dict) or params.get("name") != binding:
                    continue
                raw = params.get("payload")
                if not isinstance(raw, str):
                    continue
                try:
                    payload = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if payload == {"run": token, "owner": 1} and type(payload["owner"]) is int:
                    return True
            return False

        try:
            signalled = self._remaining(deadlines) > 0 and self._bounded(deadlines, wait_for_signal)
        except CdpError:
            self._abandoned = True
            raise
        self.counts["signalled" if signalled else "deadline_expired"] += 1

    def frame(self, *, state=True):
        self._episode._check_active()
        pending, self._pending = self._pending, None
        if pending is not None:
            try:
                self._wait(*pending)
            except Exception as exc:
                self._record_error("wait", exc)
        self._episode._check_active()
        frame = self._capsule.frame(state=state)
        self._episode._check_active()
        return frame


class _OwnerDispatch:
    """Keep the original capsule identity at the host admission seam."""

    def __init__(self, integration, capsule, capture):
        self._integration = integration
        self._capsule = capsule
        self._capture = capture

    def __getattr__(self, name):
        return getattr(self._integration, name)

    def select_script(self, before, description):
        script = self._integration.select_script(before, description)
        if script is not None and self._capture is not None:
            self._capture._refuse("script_capture_binding_unavailable", after_dispatch=False)
        return script

    def dispatch(self, capsule, action, send):
        return self._integration.dispatch(self._capsule, action, send)


def run_viewpoint_episode(capsule, describer, decider, *, episode=None, seat_id=None,
                          trust_domain=None, clock=time.monotonic, max_ms=30000,
                          after_timeout_ms=1500, integration=None, **options):
    """Run the pinned Wender loop over the host's admitted capsule interface.

    An explicit episode supplies configuration and its lifecycle handle. With
    no episode, the environment may select the legacy cold path only.
    """
    from wender.learn.cu_loop import BridgeDescriber, WarmBridgeDescriber, run_loop

    kwargs = dict(seat_id=seat_id, trust_domain=trust_domain, clock=clock,
                  max_ms=max_ms, after_timeout_ms=after_timeout_ms, **options)
    if episode is None:
        settings = ViewPointSettings.from_environment()
        if settings.browser_readiness or settings.warm_bridge:
            raise ViewPointScopeError("ViewPoint opt-ins require an authenticated capsule scope")
        return run_loop(capsule, describer, decider, integration=integration, **kwargs)
    if not isinstance(episode, ViewPointEpisode):
        raise TypeError("ViewPointEpisode required")

    with episode._activate(capsule, seat_id, trust_domain):
        owner_capsule = capsule
        capture = readiness = None
        if episode._capture_binding is not None:
            capture = CaptureBindingCapsule(capsule, episode._capture_binding, episode,
                                            max_ms / 1000)
            kwargs["trace"] = capture.trace(kwargs["trace"])
            capsule = capture
        if episode._settings.browser_readiness:
            readiness = _ReadinessCapsule(capsule, episode, clock, max_ms, after_timeout_ms)
            capsule = readiness
        if capsule is not owner_capsule and integration is not None:
            integration = _OwnerDispatch(integration, owner_capsule, capture)
        if episode._settings.warm_bridge:
            if type(describer) is not BridgeDescriber:
                raise ViewPointScopeError("ViewPoint warm bridge requires the standard cold describer")
            warm_type = WarmBridgeDescriber
            if capture is not None:
                class CaptureBoundWarmDescriber(WarmBridgeDescriber):
                    def _describe_bound(self, frame, *, prev=None):
                        result = super()._describe_bound(frame, prev=prev)
                        return capture.validate_description(frame, result)

                warm_type = CaptureBoundWarmDescriber
            with episode._lock:
                episode._check_active()
                episode._warm = describer = warm_type(
                    capsule, seat_id=seat_id, trust_domain=trust_domain,
                    ve_root=describer.engine.ve_root, timeout=describer.engine.timeout,
                    masks=describer.masks, marks=describer.marks)
        elif capture is not None:
            describer = capture.describe_with(describer)
        result = run_loop(capsule, describer, decider, integration=integration, **kwargs)
        with episode._wake:
            if result["failure"] is None:
                try:
                    episode._check_active()
                except ViewPointScopeError as exc:
                    failure = dict(result["terminal_attempt"], stage="post_loop",
                                   error_class=type(exc).__name__)
                    result.update(failure=failure, stop_reason="failure", outcome="stopped",
                                  goal_verified=False, goal_evidence="not_reached")
            if capture is not None:
                result["lv_tap"] = capture.result(result)
        if readiness is not None:
            result["readiness"] = readiness.counts
        return result
