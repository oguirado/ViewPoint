#![forbid(unsafe_code)]
//! Admission control for every proposal, host event and capsule slot operation.
//! [TARGET, unit decision] Capsule slots fence source/copy-destination profiles
//! independently of surface states. UI confirmation is mandatory; native custody
//! remains adapter-owned. Retain at most 256 operation outcomes per session;
//! unknown create/effect outcomes stay fenced until authoritative reconciliation.
//! [TARGET, unit decision] Pending creates only fence slot work; count concurrent
//! creates per profile and bind lifecycle/profile evidence in a single journal event.
//! [TARGET, unit decision] Trusted host events form a private replay ABI, not
//! component messages. Callers serialize Authority access and authenticate host
//! events; proposals enter only through closed decoding and peer binding.
//! [TARGET, unit decision] Scroll dx/dy must fit signed 32-bit executor inputs;
//! larger deltas return OutOfBounds before reservation and again before dispatch.
//! [TARGET, unit decision] Scroll and wait are unsupported by the native adapter;
//! after numeric/budget rails they receive Policy before reservation or dispatch.
//! Budget counts admitted attempts; unknown dispatched work is never refunded.
//! Each proposal is dispatched at most once, below its retry ceiling; retries
//! require a new frame-bound admission. Receipt here settles execution only,
//! and never claims that an outcome was verified.
//! [TARGET, unit decision] Destroyed and Lost surfaces are terminal tombstones.
//! Metadata updates preserve admitted verbs; DispatchFailed releases only provably
//! unqueued work, without refunding its admitted-attempt budget.
//! [TARGET, unit decision] Explicit Lost/Destroyed transitions permanently revoke
//! liveness; metadata updates and late frames cannot resurrect a non-live surface.
//! Control cession still cancels work.
//! [TARGET, unit decision] HumanInput admits UI surface_request/v0.2 op="input"
//! (click/key/type/scroll) only when the surface is live, not agent_controlled,
//! free of lease/draining conflicts, within frame/delta bounds, and with budget.
use crate::wire::payload::{
    ActionProposal, ActionProposalAction, ActionProposalExpectation, CapsuleStateEvent,
    CapsuleStateEventSchema, CapsuleStateOp, CapsuleStatePhase, CapsuleStateRequest,
};
use crate::wire::Optional;
use crate::{decode_envelope, Command, Component, Endpoint, Envelope, Refusal};
use serde::{Deserialize, Serialize};
#[cfg(test)]
mod role_switch_tests;
use std::collections::{BTreeMap, BTreeSet};

crate::wire::error_type!(AdmissionError {
    InvalidInput,
    OutOfBounds,
    Overflow
});
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AdmissionRequest {
    raw: String,
    envelope: Envelope,
    epoch: u64,
    received_ns: u64,
    // Older archives and in-process callers already bind the decoded proposal
    // in raw. The serve path also retains the complete incoming carrier.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) boundary_sha256: Option<String>,
}
impl AdmissionRequest {
    pub fn decode(
        raw: &str,
        peer: &Endpoint,
        session: &str,
        epoch: u64,
        received_ns: u64,
    ) -> Result<Self, AdmissionError> {
        let envelope = decode_envelope(raw).map_err(|error| match error {
            crate::DecodeError::OutOfBounds => AdmissionError::OutOfBounds,
            _ => AdmissionError::InvalidInput,
        })?;
        if envelope.from != *peer
            || envelope.session_id != session
            || envelope.to.component != Component::Core
            || !matches!(envelope.body, Command::ActionProposal(_))
        {
            return Err(AdmissionError::InvalidInput);
        }
        Ok(Self {
            raw: raw.into(),
            envelope,
            epoch,
            received_ns,
            boundary_sha256: None,
        })
    }
    pub(crate) fn matches_boundary(&self, mut envelope: Envelope) -> bool {
        if let Command::MvToolCall(call) = &envelope.body {
            let crate::wire::payload::MvToolCall::Case2(propose) = call.as_ref() else {
                return false;
            };
            envelope.body = Command::ActionProposal(Box::new(propose.args.proposal.clone()));
        }
        envelope == self.envelope
    }
    pub(crate) fn proposal(&self) -> Result<&ActionProposal, AdmissionError> {
        match &self.envelope.body {
            Command::ActionProposal(p) => Ok(p),
            _ => Err(AdmissionError::InvalidInput),
        }
    }
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Frame {
    pub sha256: String,
    pub generation: u64,
    pub width: u64,
    pub height: u64,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Surface {
    pub display: String,
    pub owner: Endpoint,
    pub agent_controlled: bool,
    pub live: bool,
    pub frame: Option<Frame>,
    pub refresh_after: Option<u64>,
    pub allowed_verbs: Vec<String>,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Pending {
    request: AdmissionRequest,
    deadline_ns: u64,
    dispatched: bool,
    unknown: bool,
}
/// [TARGET, unit decision] Private, journalled daemon lifecycle ABI.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", content = "surface", deny_unknown_fields)]
pub enum LifecycleUpdate {
    Created(Surface),
    Updated(Surface),
    Lost,
    Destroyed,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "event", deny_unknown_fields)]
pub enum Input {
    /// [TARGET, unit decision] Slot authority is separate from surface lifecycle.
    CapsuleStateRequest {
        sender: Endpoint,
        request: CapsuleStateRequest,
    },
    CapsuleStateEvent {
        epoch: u64,
        #[serde(rename = "result")]
        event: CapsuleStateEvent,
    },
    /// Journal a create-in-flight fence before forwarding to the daemon. A failed
    /// or unknown create remains fenced until authoritative binding/reconciliation.
    ProfileCreate {
        profile_id: String,
    },
    /// Atomically journal lifecycle and its authoritative profile evidence.
    ProfileLifecycle {
        surface_id: String,
        profile_id: String,
        update: LifecycleUpdate,
    },
    ProfileBind {
        surface_id: String,
        profile_id: String,
    },
    RewindRequest {
        request: crate::wire::rewind::RewindRequest,
        caller: Endpoint,
        agent: Endpoint,
        received_ns: u64,
        enabled: bool,
    },
    RewindEvent {
        notice: crate::wire::rewind::RewindEvent,
        executor_epoch: u64,
    },
    RewindUncertain,

    GuestCommandRequest {
        request: crate::wire::guest_command::GuestCommandRequest,
        caller: Endpoint,
        agent: Endpoint,
        other_resources: bool,
        received_ns: u64,
    },
    GuestCommandEvent {
        notice: crate::wire::guest_command::GuestCommandEvent,
        executor_epoch: u64,
    },
    GuestCommandUncertain,
    GuestCommandRefused {
        request_id: String,
    },

    HeadlessRequest {
        request: crate::wire::headless::HeadlessRequest,
        caller: Endpoint,
        agent: Endpoint,
        graphical_seen: bool,
        received_ns: u64,
    },
    HeadlessEvent {
        notice: crate::wire::headless::HeadlessEvent,
        executor_epoch: u64,
    },
    HeadlessUncertain,
    /// [TARGET, unit decision] Journal closed lifecycle requests before forwarding.
    SurfaceRequest {
        request: crate::wire::payload::SurfaceRequest,
    },
    /// A daemon error is an observation, not a surface authority transition.
    SurfaceNotice,
    /// [TARGET, unit decision] Daemon lifecycle changes preserve authority fences.
    Lifecycle {
        surface_id: String,
        update: LifecycleUpdate,
    },
    Refuse {
        reason: Refusal,
    },
    Connect,
    Surface {
        id: String,
        surface: Surface,
    },
    Frame {
        surface_id: String,
        frame: Frame,
    },
    Propose(AdmissionRequest),
    Dispatch {
        proposal_id: String,
        now_ns: u64,
    },
    DispatchFailed {
        proposal_id: String,
        epoch: u64,
    },
    Receipt {
        proposal_id: String,
        epoch: u64,
    },
    TakeControl {
        surface_id: String,
    },
    ReleaseControl {
        surface_id: String,
    },
    BeginRoleSwitch {
        sender: Endpoint,
        request_id: String,
        surface_id: String,
        human: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        fenced: bool,
    },
    FinishRoleSwitch {
        request_id: String,
        surface_id: String,
        success: bool,
    },
    Drain {
        proposal_id: String,
        epoch: u64,
    },
    HumanInput {
        request: crate::wire::payload::SurfaceRequestCase5,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Outcome {
    pub core_seq: u64,
    pub reason: Option<Refusal>,
    pub dispatch: bool,
    pub cancelled: Vec<String>,
    pub cancellation_reason: Option<Refusal>,
    pub control_ready: bool,
}
/// [TARGET, unit decision] Bounded operation history provides idempotent replies.
/// Pending work stays fenced on reconnect/recovery; no blind destructive retry.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SlotOperation {
    pub request: CapsuleStateRequest,
    pub sender: Endpoint,
    pub epoch: u64,
    pub event: CapsuleStateEvent,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RoleSwitchPending {
    pub sender: Endpoint,
    pub request_id: String,
    pub human: bool,
    pub prior_agent_controlled: bool,
}
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CoreState {
    pub session_id: String,
    pub core_seq: u64,
    pub epoch: u64,
    pub remaining_budget: u64,
    #[serde(default, skip_serializing_if = "crate::headless::State::is_empty")]
    pub headless: crate::headless::State,
    #[serde(default, skip_serializing_if = "crate::guest_command::State::is_empty")]
    pub guest_command: crate::guest_command::State,
    #[serde(default, skip_serializing_if = "crate::rewind_flow::State::is_empty")]
    pub rewind: crate::rewind_flow::State,
    pub surfaces: BTreeMap<String, Surface>,
    /// Surface keys; display conflicts are checked against every leased surface.
    pub leases: BTreeMap<String, String>,
    pub pending: BTreeMap<String, Pending>,
    pub draining: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub slot_ops: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub slot_history: BTreeMap<String, SlotOperation>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub profile_surfaces: BTreeMap<String, String>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    pub profile_creates: BTreeSet<String>,
    /// Additional in-flight creates beyond the first; preserve old snapshots.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub profile_create_extras: BTreeMap<String, u64>,
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    destroyed: BTreeSet<String>,
    /// Opening role inferred from creation, changed only by explicit correlated role transfer.
    #[serde(default, skip_serializing_if = "BTreeSet::is_empty")]
    human_roles: BTreeSet<String>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub role_switches: BTreeMap<String, RoleSwitchPending>,
    seen: BTreeSet<String>,
    messages: BTreeSet<String>,
    lane_nonces: BTreeMap<String, BTreeSet<String>>,
    lane_sequences: BTreeMap<String, u64>,
    nonces: BTreeMap<String, BTreeSet<String>>,
    sequences: BTreeMap<String, u64>,
}
fn identity(endpoint: &Endpoint) -> Result<String, AdmissionError> {
    serde_json::to_string(endpoint).map_err(|_| AdmissionError::InvalidInput)
}
impl CoreState {
    pub fn session(session_id: &str) -> Result<Self, AdmissionError> {
        Self::new(session_id, 10_000)
    }
    /// Whether the operator holds this surface through a completed role switch.
    pub(crate) fn human_holds(&self, surface_id: &str) -> bool {
        self.human_roles.contains(surface_id)
    }

    pub fn new(session_id: &str, budget: u64) -> Result<Self, AdmissionError> {
        if session_id.is_empty() || session_id.len() > 128 {
            return Err(AdmissionError::InvalidInput);
        }
        Ok(Self {
            session_id: session_id.into(),
            core_seq: 0,
            epoch: 0,
            remaining_budget: budget,
            headless: crate::headless::State::default(),
            guest_command: crate::guest_command::State::default(),
            rewind: crate::rewind_flow::State::default(),
            surfaces: BTreeMap::new(),
            leases: BTreeMap::new(),
            pending: BTreeMap::new(),
            draining: BTreeMap::new(),
            slot_ops: BTreeMap::new(),
            slot_history: BTreeMap::new(),
            profile_surfaces: BTreeMap::new(),
            profile_creates: BTreeSet::new(),
            profile_create_extras: BTreeMap::new(),
            destroyed: BTreeSet::new(),
            human_roles: BTreeSet::new(),
            role_switches: BTreeMap::new(),
            seen: BTreeSet::new(),
            messages: BTreeSet::new(),
            lane_nonces: BTreeMap::new(),
            lane_sequences: BTreeMap::new(),
            nonces: BTreeMap::new(),
            sequences: BTreeMap::new(),
        })
    }
    pub fn snapshot(&self) -> Result<Vec<u8>, AdmissionError> {
        crate::journal::canonical_bytes(
            &serde_json::to_value(self).map_err(|_| AdmissionError::InvalidInput)?,
        )
        .map_err(|_| AdmissionError::InvalidInput)
    }
    pub fn domain_snapshot(&self) -> Result<Vec<u8>, AdmissionError> {
        let mut value = serde_json::json!({"surfaces":self.surfaces,"leases":self.leases,"pending":self.pending,"draining":self.draining,"destroyed":self.destroyed,"budget":self.remaining_budget,"epoch":self.epoch});
        if !self.human_roles.is_empty() {
            value["human_roles"] = serde_json::to_value(&self.human_roles)
                .map_err(|_| AdmissionError::InvalidInput)?;
        }
        if !self.role_switches.is_empty() {
            value["role_switches"] = serde_json::to_value(&self.role_switches)
                .map_err(|_| AdmissionError::InvalidInput)?;
        }
        for (name, field) in [
            ("slot_ops", serde_json::to_value(&self.slot_ops)),
            ("slot_history", serde_json::to_value(&self.slot_history)),
            (
                "profile_surfaces",
                serde_json::to_value(&self.profile_surfaces),
            ),
            (
                "profile_creates",
                serde_json::to_value(&self.profile_creates),
            ),
            (
                "profile_create_extras",
                serde_json::to_value(&self.profile_create_extras),
            ),
        ] {
            let field = field.map_err(|_| AdmissionError::InvalidInput)?;
            if field.as_object().is_some_and(|v| !v.is_empty())
                || field.as_array().is_some_and(|v| !v.is_empty())
            {
                value[name] = field;
            }
        }
        crate::journal::canonical_bytes(&value).map_err(|_| AdmissionError::InvalidInput)
    }
    fn settle_profile_create(&mut self, profile: &str) {
        if let Some(count) = self.profile_create_extras.get_mut(profile) {
            *count -= 1;
            if *count == 0 {
                self.profile_create_extras.remove(profile);
            }
        } else {
            self.profile_creates.remove(profile);
        }
    }
    fn profile_busy(&self, profile: &str) -> bool {
        self.profile_creates.contains(profile)
            || self.slot_ops.contains_key(profile)
            || self.surfaces.iter().any(|(id, surface)| {
                // Legacy live surfaces without profile evidence fence all slots.
                let matches = self.profile_surfaces.get(id).is_none_or(|p| p == profile);
                matches
                    && (surface.live
                        || self.leases.contains_key(id)
                        || self.draining.values().any(|sid| sid == id)
                        || (!self.is_destroyed(id) && !surface.live))
            })
    }
    fn reduce_slot_request(
        &mut self,
        sender: &Endpoint,
        request: &CapsuleStateRequest,
        out: &mut Outcome,
    ) -> Result<(), AdmissionError> {
        if sender.component != Component::Ui {
            out.reason = Some(Refusal::Policy);
            return Ok(());
        }
        if let Some(previous) = self.slot_history.get(&request.operation_id) {
            if previous.request != *request || previous.sender != *sender {
                out.reason = Some(Refusal::Policy);
            } else if previous.event.event == CapsuleStatePhase::Refused {
                out.reason = Some(
                    if previous.event.reason_code == Optional::Present("BUDGET_EXCEEDED".into()) {
                        Refusal::BudgetExceeded
                    } else {
                        Refusal::Policy
                    },
                );
            }
            return Ok(());
        }
        // [TARGET, unit decision] Retain at most 256 outcomes per session rather
        // than evicting idempotency evidence. Journal/budget limits still apply.
        if self.slot_history.len() >= 256 {
            out.reason = Some(Refusal::Policy);
            return Ok(());
        }
        let destination = match &request.destination_profile_id {
            Optional::Present(profile) => Some(profile.as_str()),
            Optional::Missing => None,
        };
        let copy = request.op == CapsuleStateOp::Copy;
        let mut reason = None;
        if !request.credential_copy_confirmed
            || (copy != destination.is_some())
            || destination == Some(request.profile_id.as_str())
            || self.profile_busy(&request.profile_id)
            || destination.is_some_and(|p| self.profile_busy(p))
            || request.profile_id.starts_with("mv-")
            || destination.is_some_and(|p| p.starts_with("mv-"))
        {
            reason = Some(Refusal::Policy);
        } else if self.remaining_budget == 0 {
            reason = Some(Refusal::BudgetExceeded);
        }
        let mut event = CapsuleStateEvent {
            schema: CapsuleStateEventSchema::Value,
            slots: Optional::Missing,
            operation_id: request.operation_id.clone(),
            op: request.op.clone(),
            profile_id: request.profile_id.clone(),
            slot_id: request.slot_id.clone(),
            event: CapsuleStatePhase::Accepted,
            reason_code: Optional::Missing,
            generation: Optional::Missing,
            sha256: Optional::Missing,
        };
        if let Some(refused) = reason {
            event.event = CapsuleStatePhase::Refused;
            event.reason_code = Optional::Present(
                if refused == Refusal::BudgetExceeded {
                    "BUDGET_EXCEEDED"
                } else {
                    "POLICY"
                }
                .into(),
            );
            out.reason = Some(refused);
        } else {
            self.remaining_budget -= 1;
            self.slot_ops
                .insert(request.profile_id.clone(), request.operation_id.clone());
            if let Some(profile) = destination {
                self.slot_ops
                    .insert(profile.into(), request.operation_id.clone());
            }
            out.dispatch = true;
        }
        self.slot_history.insert(
            request.operation_id.clone(),
            SlotOperation {
                request: request.clone(),
                sender: sender.clone(),
                epoch: self.epoch,
                event,
            },
        );
        Ok(())
    }
    fn reduce_slot_event(&mut self, epoch: u64, event: &CapsuleStateEvent, out: &mut Outcome) {
        let Some(operation) = self.slot_history.get_mut(&event.operation_id) else {
            out.reason = Some(Refusal::Policy);
            return;
        };
        if epoch != self.epoch
            || epoch != operation.epoch
            || event.op != operation.request.op
            || event.profile_id != operation.request.profile_id
            || event.slot_id != operation.request.slot_id
            || operation.event.event != CapsuleStatePhase::Accepted
            || !self.slot_ops.values().any(|id| id == &event.operation_id)
        {
            out.reason = Some(Refusal::Policy);
            return;
        }
        if event.event != CapsuleStatePhase::Accepted {
            operation.event = event.clone();
            self.slot_ops.retain(|_, id| id != &event.operation_id);
        }
    }
    pub fn is_destroyed(&self, id: &str) -> bool {
        self.destroyed.contains(id)
    }
    /// Retained tombstones are history; active/lost or unresolved resources are
    /// current custody. Lost is never inferred closed from live=false alone.
    pub fn has_unclosed_graphical_custody(&self) -> bool {
        !self.slot_ops.is_empty()
            || !self.profile_creates.is_empty()
            || !self.profile_create_extras.is_empty()
            || self.surfaces.keys().any(|id| !self.is_destroyed(id))
            || !self.leases.is_empty()
            || !self.pending.is_empty()
            || !self.draining.is_empty()
    }
    /// Pure deterministic reduction. Persistence callers publish only after fsync.
    pub fn apply(&mut self, input: &Input) -> Result<Outcome, AdmissionError> {
        let mut candidate = self.clone();
        let out = candidate.reduce(input)?;
        *self = candidate;
        Ok(out)
    }
    fn reduce(&mut self, input: &Input) -> Result<Outcome, AdmissionError> {
        let next = self
            .core_seq
            .checked_add(1)
            .ok_or(AdmissionError::Overflow)?;
        let mut out = Outcome {
            core_seq: next,
            reason: None,
            dispatch: false,
            cancelled: Vec::new(),
            cancellation_reason: None,
            control_ready: false,
        };
        match input {
            Input::RewindRequest {
                request,
                caller,
                agent,
                received_ns,
                enabled,
            } => {
                if !enabled
                    || self.remaining_budget == 0
                    || self
                        .rewind
                        .submit(
                            request,
                            &self.guest_command,
                            caller,
                            agent,
                            &self.session_id,
                            *received_ns,
                        )
                        .is_err()
                {
                    out.reason = Some(Refusal::Policy);
                } else {
                    self.remaining_budget -= 1;
                }
            }
            Input::RewindEvent {
                notice,
                executor_epoch,
            } => {
                if *executor_epoch != self.epoch || self.rewind.observe(notice).is_err() {
                    out.reason = Some(Refusal::Policy);
                } else if notice.0["event"] == "completed"
                    && !self.rewind.stopping
                    && self
                        .rewind
                        .session
                        .as_ref()
                        .is_some_and(|s| s["phase"] == "ready")
                {
                    if let (Some(t), Some(g)) =
                        (&self.rewind.target, self.guest_command.session.as_mut())
                    {
                        g["generation"] = serde_json::json!(t.generation);
                        g["job"] = serde_json::Value::Null;
                        g["controls"] = serde_json::json!({"cancel":null,"stop":null});
                        g["phase"] = serde_json::json!("ready");
                    }
                    self.guest_command.unknown = false;
                    self.guest_command.stdout.clear();
                    self.guest_command.stderr.clear();
                    self.guest_command.run_id = None;
                    self.guest_command.run_params = None;
                }
            }
            Input::RewindUncertain => self.rewind.mark_unknown(),
            Input::GuestCommandRequest {
                request,
                caller,
                agent,
                other_resources,
                received_ns,
            } => {
                let cleanup = matches!(request.0["op"].as_str(), Some("cancel" | "stop"));
                let mut candidate_gc = self.guest_command.clone();
                let result = self
                    .rewind
                    .prepare_stop(&request.0, &mut candidate_gc)
                    .and_then(|_| {
                        candidate_gc.submit(
                            request,
                            caller,
                            agent,
                            &self.session_id,
                            *received_ns,
                            *other_resources
                                || self.headless.held
                                || self.has_unclosed_graphical_custody(),
                        )
                    });
                if (!cleanup && (self.remaining_budget == 0 || !self.rewind.allows_command()))
                    || result.is_err()
                {
                    out.reason = Some(Refusal::Policy);
                } else {
                    self.guest_command = candidate_gc;
                    if request.0["op"] == "stop" {
                        self.rewind.begin_stop();
                    }
                    if !cleanup {
                        self.remaining_budget -= 1;
                    }
                }
            }
            Input::GuestCommandEvent {
                notice,
                executor_epoch,
            } => {
                if *executor_epoch != self.epoch
                    || self.rewind.stale_gc(&notice.0)
                    || self.guest_command.observe(notice).is_err()
                {
                    out.reason = Some(Refusal::Policy);
                } else if notice.0["event"] == "stopped" {
                    self.rewind.gc_stopped(&notice.0["session"]);
                }
            }
            Input::GuestCommandUncertain => {
                self.guest_command.uncertain();
                self.rewind.mark_unknown();
            }
            Input::GuestCommandRefused { request_id } => {
                if self.guest_command.rejected.len() < 256 {
                    self.guest_command.rejected.insert(request_id.clone());
                }
                out.reason = Some(Refusal::Policy);
            }

            Input::HeadlessRequest {
                request,
                caller,
                agent,
                graphical_seen,
                received_ns,
            } => {
                let cleanup = request.0["op"] == "stop";
                let deadline = received_ns
                    .checked_add(35_000_000_000)
                    .filter(|n| *n <= crate::MAX_WIRE_INTEGER);
                if (request.0["op"] == "create" && self.guest_command.held)
                    || deadline.is_none()
                    || (!cleanup && self.remaining_budget == 0)
                    || self
                        .headless
                        .submit(
                            request,
                            caller,
                            agent,
                            self.epoch,
                            *graphical_seen || !self.surfaces.is_empty(),
                        )
                        .is_err()
                {
                    out.reason = Some(Refusal::Policy);
                } else {
                    self.headless.pending.as_mut().unwrap().deadline_ns = deadline;
                    if !cleanup {
                        self.remaining_budget -= 1;
                    }
                }
            }
            Input::HeadlessEvent {
                notice,
                executor_epoch,
            } => {
                if *executor_epoch != self.epoch
                    || self.headless.observe(notice, *executor_epoch).is_err()
                {
                    out.reason = Some(Refusal::Policy);
                }
            }
            Input::HeadlessUncertain => self.headless.uncertain(),
            Input::CapsuleStateRequest { sender, request } => {
                self.reduce_slot_request(sender, request, &mut out)?;
            }
            Input::CapsuleStateEvent { epoch, event } => {
                self.reduce_slot_event(*epoch, event, &mut out);
            }
            Input::ProfileCreate { profile_id } => {
                if self.slot_ops.contains_key(profile_id) {
                    out.reason = Some(Refusal::Policy);
                } else if !self.profile_creates.insert(profile_id.clone()) {
                    let count = self
                        .profile_create_extras
                        .entry(profile_id.clone())
                        .or_default();
                    *count = count.checked_add(1).ok_or(AdmissionError::Overflow)?;
                }
            }
            Input::ProfileBind {
                surface_id,
                profile_id,
            } => {
                if !self.surfaces.contains_key(surface_id)
                    || self
                        .profile_surfaces
                        .get(surface_id)
                        .is_some_and(|old| old != profile_id)
                    || self.slot_ops.contains_key(profile_id)
                {
                    out.reason = Some(Refusal::Policy);
                } else if self
                    .profile_surfaces
                    .insert(surface_id.clone(), profile_id.clone())
                    .is_none()
                {
                    self.settle_profile_create(profile_id);
                }
            }
            Input::SurfaceRequest { request } => {
                let value =
                    serde_json::to_value(request).map_err(|_| AdmissionError::InvalidInput)?;
                if (value["op"] == "create" && (self.headless.held || self.guest_command.held))
                    || !matches!(
                        value["op"].as_str(),
                        Some(
                            "create" | "destroy" | "list" | "frame_subscribe" | "frame_unsubscribe"
                        )
                    )
                    || (value["op"] == "create"
                        && value["params"]["profile_id"]
                            .as_str()
                            .is_some_and(|profile| self.slot_ops.contains_key(profile)))
                    || value["params"]["surface_id"].as_str().is_some_and(|id| {
                        // [TARGET, unit decision] Explicit Stop may retire a lost human
                        // binding; this grants no input, frames or renewed liveness.
                        self.is_destroyed(id)
                            || self
                                .surfaces
                                .get(id)
                                .is_some_and(|s| !s.live && value["op"] != "destroy")
                    })
                    || !valid_surface_create_policy(request)
                {
                    out.reason = Some(Refusal::Policy);
                } else if self.remaining_budget == 0 {
                    out.reason = Some(Refusal::BudgetExceeded);
                } else {
                    self.remaining_budget -= 1;
                }
            }
            Input::HumanInput { request } => {
                let p = &request.params;
                if let ActionProposalAction::Case3(a) = &p.action {
                    if i32::try_from(a.dx).is_err() || i32::try_from(a.dy).is_err() {
                        out.reason = Some(Refusal::OutOfBounds);
                        self.core_seq = next;
                        return Ok(out);
                    }
                }
                if self.human_roles.contains(&p.surface_id)
                    || self.role_switches.contains_key(&p.surface_id)
                    || self.is_destroyed(&p.surface_id)
                    || self.epoch == 0
                    || self.seen.contains(&p.proposal_id)
                    || self.pending.contains_key(&p.proposal_id)
                    || self.draining.contains_key(&p.proposal_id)
                {
                    out.reason = Some(Refusal::Policy);
                } else if let Some(s) = self.surfaces.get(&p.surface_id) {
                    let conflict = self.draining.values().any(|sid| sid == &p.surface_id)
                        || self.leases.iter().any(|(sid, _)| {
                            sid == &p.surface_id
                                || self
                                    .surfaces
                                    .get(sid)
                                    .is_some_and(|other| other.display == s.display)
                        });
                    if !s.live {
                        out.reason = Some(Refusal::Policy);
                    } else if s.agent_controlled || conflict {
                        out.reason = Some(Refusal::LockedByOther);
                    } else if matches!(
                        p.action,
                        ActionProposalAction::Case4(_)
                            | ActionProposalAction::Case5(_)
                            | ActionProposalAction::Case6(_)
                    ) {
                        out.reason = Some(Refusal::Policy);
                    } else if let ActionProposalAction::Case1(a) = &p.action {
                        if a.keys.is_empty()
                            || a.keys.iter().any(|k| k.is_empty() || k.contains('\0'))
                            || a.keys.join("+").len() > 32
                        {
                            out.reason = Some(Refusal::Policy);
                        } else if self.remaining_budget == 0 {
                            out.reason = Some(Refusal::BudgetExceeded);
                        }
                    } else if let ActionProposalAction::Case2(a) = &p.action {
                        if a.text.is_empty() || a.text.len() > 16384 || a.text.contains('\0') {
                            out.reason = Some(Refusal::Policy);
                        } else if self.remaining_budget == 0 {
                            out.reason = Some(Refusal::BudgetExceeded);
                        }
                    } else if let ActionProposalAction::Case0(a) = &p.action {
                        if s.frame
                            .as_ref()
                            .is_none_or(|f| a.x >= f.width || a.y >= f.height)
                        {
                            out.reason = Some(Refusal::OutOfBounds);
                        } else if self.remaining_budget == 0 {
                            out.reason = Some(Refusal::BudgetExceeded);
                        }
                    } else if matches!(p.action, ActionProposalAction::Case3(_)) {
                        if s.frame.is_none() {
                            out.reason = Some(Refusal::OutOfBounds);
                        } else if self.remaining_budget == 0 {
                            out.reason = Some(Refusal::BudgetExceeded);
                        }
                    }
                    if out.reason.is_none() {
                        self.remaining_budget = self
                            .remaining_budget
                            .checked_sub(1)
                            .ok_or(AdmissionError::Overflow)?;
                        self.seen.insert(p.proposal_id.clone());
                        out.dispatch = true;
                    }
                } else {
                    out.reason = Some(Refusal::Policy);
                }
            }
            Input::SurfaceNotice => {}
            Input::Refuse { reason } => out.reason = Some(*reason),
            Input::Lifecycle { surface_id, .. }
            | Input::ProfileLifecycle { surface_id, .. }
            | Input::Frame { surface_id, .. }
            | Input::TakeControl { surface_id }
            | Input::ReleaseControl { surface_id }
                if self.is_destroyed(surface_id) =>
            {
                out.reason = Some(Refusal::Policy);
            }
            Input::Lifecycle { surface_id, update }
            | Input::ProfileLifecycle {
                surface_id, update, ..
            } => {
                let profile = match input {
                    Input::ProfileLifecycle { profile_id, .. } => Some(profile_id),
                    _ => None,
                };
                if profile.is_some_and(|profile| {
                    self.slot_ops.contains_key(profile)
                        || self
                            .profile_surfaces
                            .get(surface_id)
                            .is_some_and(|old| old != profile)
                }) {
                    out.reason = Some(Refusal::Policy);
                    self.core_seq = next;
                    return Ok(out);
                }
                match update {
                    LifecycleUpdate::Created(surface) => {
                        if self.headless.held
                            || self.guest_command.held
                            || surface_id.is_empty()
                            || surface.display.is_empty()
                            || surface.frame.is_some()
                            || self.surfaces.contains_key(surface_id)
                        {
                            out.reason = Some(Refusal::Policy);
                        } else {
                            if !surface.agent_controlled {
                                self.human_roles.insert(surface_id.clone());
                            }
                            self.surfaces.insert(surface_id.clone(), surface.clone());
                        }
                    }
                    _ => {
                        if let Some(old) = self.surfaces.get_mut(surface_id) {
                            match update {
                                LifecycleUpdate::Updated(surface) => {
                                    if surface.display.is_empty() || surface.frame.is_some() {
                                        return Err(AdmissionError::InvalidInput);
                                    }
                                    if !old.live {
                                        out.reason = Some(Refusal::Policy);
                                    } else {
                                        old.display = surface.display.clone();
                                        old.live |= surface.live;
                                        old.agent_controlled &= surface.agent_controlled;
                                        // Wire metadata carries no capability grant.
                                    }
                                }
                                LifecycleUpdate::Lost => {
                                    if !old.live {
                                        out.reason = Some(Refusal::Policy);
                                    } else {
                                        old.live = false;
                                    }
                                }
                                LifecycleUpdate::Destroyed => {
                                    old.live = false;
                                    self.destroyed.insert(surface_id.clone());
                                }
                                LifecycleUpdate::Created(_) => unreachable!(),
                            }
                            if out.reason.is_none() {
                                old.refresh_after = Some(next);
                                if !old.live || !old.agent_controlled {
                                    out.cancelled = self.cancel_surface(surface_id);
                                    out.cancellation_reason =
                                        Some(Refusal::SurfaceNotAgentControlled);
                                }
                            }
                        } else {
                            out.reason = Some(Refusal::Policy);
                        }
                    }
                }
                if out.reason.is_none() {
                    if let Some(profile) = profile {
                        if !self.profile_surfaces.contains_key(surface_id) {
                            self.profile_surfaces
                                .insert(surface_id.clone(), profile.clone());
                            self.settle_profile_create(profile);
                        }
                    }
                }
            }
            Input::Connect => {
                self.headless.uncertain();
                self.guest_command.uncertain();
                self.rewind.mark_unknown();
                self.epoch = self.epoch.checked_add(1).ok_or(AdmissionError::Overflow)?;
                for p in self.pending.values_mut() {
                    // Only a durable Dispatch can have reached the executor.
                    // Undispatched admissions remain cancellable without a receipt.
                    p.unknown |= p.dispatched;
                }
                for s in self.surfaces.values_mut() {
                    s.refresh_after = Some(next);
                }
            }
            Input::Surface { id, surface } => {
                if id.is_empty() || surface.display.is_empty() || self.surfaces.contains_key(id) {
                    return Err(AdmissionError::InvalidInput);
                }
                if let Some(f) = &surface.frame {
                    validate_frame(f)?;
                }
                self.surfaces.insert(id.clone(), surface.clone());
            }
            Input::Frame { surface_id, frame } => {
                validate_frame(frame)?;
                let s = self
                    .surfaces
                    .get_mut(surface_id)
                    .ok_or(AdmissionError::InvalidInput)?;
                if !s.live {
                    out.reason = Some(Refusal::Policy);
                } else {
                    if s.frame
                        .as_ref()
                        .is_some_and(|f| frame.generation <= f.generation)
                    {
                        return Err(AdmissionError::InvalidInput);
                    }
                    if s.refresh_after.is_some_and(|fence| next > fence) {
                        s.refresh_after = None;
                    }
                    s.frame = Some(frame.clone());
                }
            }
            Input::Propose(r) => {
                let p = r.proposal()?;
                // Decode again on replay, including request values built by deserialization.
                let decoded = AdmissionRequest::decode(
                    &r.raw,
                    &r.envelope.from,
                    &self.session_id,
                    r.epoch,
                    r.received_ns,
                )?;
                if decoded.envelope != r.envelope {
                    return Err(AdmissionError::InvalidInput);
                }
                let who = identity(&r.envelope.from)?;
                let duplicate = self.seen.contains(&p.proposal_id)
                    || self.messages.contains(&r.envelope.msg_id)
                    || self
                        .nonces
                        .get(&who)
                        .is_some_and(|n| n.contains(&r.envelope.nonce))
                    || self
                        .sequences
                        .get(&who)
                        .is_some_and(|s| r.envelope.seq <= *s);
                out.reason = if duplicate {
                    Some(Refusal::Policy)
                } else {
                    self.check(r, r.received_ns, false)?
                };
                if !duplicate {
                    self.seen.insert(p.proposal_id.clone());
                    self.messages.insert(r.envelope.msg_id.clone());
                    self.nonces
                        .entry(who.clone())
                        .or_default()
                        .insert(r.envelope.nonce.clone());
                    self.sequences.insert(who, r.envelope.seq);
                }
                if out.reason.is_none() {
                    if let ActionProposalAction::Case5(a) = &p.action {
                        let key = lane_key(r, p)?;
                        self.lane_nonces
                            .entry(key.clone())
                            .or_default()
                            .insert(a.payload.nonce.clone());
                        self.lane_sequences.insert(key, a.payload.seq);
                    }
                    let deadline_ns = deadline(r)?;
                    self.remaining_budget = self
                        .remaining_budget
                        .checked_sub(1)
                        .ok_or(AdmissionError::Overflow)?;
                    self.leases
                        .insert(p.surface_id.clone(), p.proposal_id.clone());
                    self.pending.insert(
                        p.proposal_id.clone(),
                        Pending {
                            request: r.clone(),
                            deadline_ns,
                            dispatched: false,
                            unknown: false,
                        },
                    );
                }
            }
            Input::Dispatch {
                proposal_id,
                now_ns,
            } => match self.pending.get(proposal_id).cloned() {
                None => out.reason = Some(Refusal::Policy),
                Some(p) => {
                    out.reason = if p.dispatched || p.unknown {
                        Some(Refusal::Policy)
                    } else {
                        self.check(&p.request, *now_ns, true)?
                    };
                    if out.reason.is_none() {
                        self.pending
                            .get_mut(proposal_id)
                            .ok_or(AdmissionError::InvalidInput)?
                            .dispatched = true;
                        out.dispatch = true;
                    } else if !p.dispatched && !p.unknown {
                        // A failed recheck consumes the old permit; require admission anew.
                        self.remove_pending(proposal_id);
                    }
                }
            },
            Input::DispatchFailed { proposal_id, epoch } => {
                if *epoch != self.epoch
                    || self
                        .pending
                        .get(proposal_id)
                        .is_none_or(|p| p.unknown || p.request.epoch != *epoch)
                {
                    out.reason = Some(Refusal::Policy);
                } else {
                    self.remove_pending(proposal_id);
                }
            }
            Input::Receipt { proposal_id, epoch } => {
                if self.pending.get(proposal_id).is_none_or(|p| {
                    *epoch != self.epoch || p.request.epoch != *epoch || !p.dispatched || p.unknown
                }) {
                    out.reason = Some(Refusal::Policy);
                } else {
                    self.remove_pending(proposal_id);
                }
            }
            Input::TakeControl { surface_id } => {
                if self.human_roles.contains(surface_id)
                    || self.role_switches.contains_key(surface_id)
                {
                    out.reason = Some(Refusal::Policy);
                    self.core_seq = next;
                    return Ok(out);
                }
                let s = self
                    .surfaces
                    .get_mut(surface_id)
                    .ok_or(AdmissionError::InvalidInput)?;
                if !s.live {
                    out.reason = Some(Refusal::Policy);
                } else {
                    s.agent_controlled = false;
                    s.refresh_after = Some(next);
                    out.cancelled = self.cancel_surface(surface_id);
                    out.control_ready = !self.draining.values().any(|sid| sid == surface_id);
                    // Each cancelled proposal carries the typed takeover refusal.
                    out.cancellation_reason = Some(Refusal::SurfaceNotAgentControlled);
                }
            }
            Input::ReleaseControl { surface_id } => {
                if self.human_roles.contains(surface_id)
                    || self.role_switches.contains_key(surface_id)
                    || self.draining.values().any(|sid| sid == surface_id)
                {
                    out.reason = Some(Refusal::Policy);
                } else {
                    let s = self
                        .surfaces
                        .get_mut(surface_id)
                        .ok_or(AdmissionError::InvalidInput)?;
                    if !s.live {
                        out.reason = Some(Refusal::Policy);
                    } else {
                        s.agent_controlled = true;
                        s.refresh_after = Some(next);
                    }
                }
            }
            Input::BeginRoleSwitch {
                sender,
                request_id,
                surface_id,
                human,
                fenced,
            } => {
                if sender.component != crate::wire::Component::Ui
                    || request_id.is_empty()
                    || request_id.len() > 128
                    || self.role_switches.contains_key(surface_id)
                    || self
                        .role_switches
                        .values()
                        .any(|p| p.request_id == *request_id)
                    || ((!*fenced || !*human)
                        && (self.pending.values().any(|p| {
                            p.request
                                .proposal()
                                .is_ok_and(|q| q.surface_id == *surface_id)
                        }) || self.draining.values().any(|sid| sid == surface_id)
                            || self.leases.contains_key(surface_id)))
                {
                    out.reason = Some(Refusal::Policy);
                } else if let Some(s) = self.surfaces.get_mut(surface_id).filter(|s| s.live) {
                    self.role_switches.insert(
                        surface_id.clone(),
                        RoleSwitchPending {
                            sender: sender.clone(),
                            request_id: request_id.clone(),
                            human: *human,
                            prior_agent_controlled: s.agent_controlled,
                        },
                    );
                    // No grant can precede the daemon's correlated acknowledgement.
                    s.agent_controlled = false;
                    s.refresh_after = Some(next);
                    if *fenced && *human {
                        out.cancelled = self.cancel_surface(surface_id);
                        out.cancellation_reason = Some(Refusal::SurfaceNotAgentControlled);
                    }
                } else {
                    out.reason = Some(Refusal::Policy);
                }
            }
            Input::FinishRoleSwitch {
                request_id,
                surface_id,
                success,
            } => {
                let pending = self.role_switches.get(surface_id).cloned();
                if let Some(p) = pending.filter(|p| p.request_id == *request_id) {
                    if let Some(s) = self.surfaces.get_mut(surface_id).filter(|s| s.live) {
                        if *success {
                            s.agent_controlled = !p.human;
                            if p.human {
                                self.human_roles.insert(surface_id.clone());
                            } else {
                                self.human_roles.remove(surface_id);
                            }
                        } else {
                            s.agent_controlled = p.prior_agent_controlled;
                        }
                        s.refresh_after = Some(next);
                        s.frame = None;
                        self.role_switches.remove(surface_id);
                    } else {
                        out.reason = Some(Refusal::Policy);
                    }
                } else {
                    out.reason = Some(Refusal::Policy);
                }
            }
            Input::Drain { proposal_id, epoch } => {
                if *epoch != self.epoch {
                    out.reason = Some(Refusal::Policy);
                } else if let Some(surface_id) = self.draining.remove(proposal_id) {
                    if self.leases.get(&surface_id) == Some(proposal_id) {
                        self.leases.remove(&surface_id);
                    }
                    out.control_ready = !self.draining.values().any(|sid| sid == &surface_id);
                } else {
                    out.reason = Some(Refusal::Policy);
                }
            }
        }
        self.core_seq = next;
        Ok(out)
    }
    fn cancel_surface(&mut self, surface_id: &str) -> Vec<String> {
        let ids: Vec<_> = self
            .pending
            .iter()
            .filter_map(|(id, p)| {
                p.request
                    .proposal()
                    .ok()
                    .filter(|p| p.surface_id == surface_id)
                    .map(|_| id.clone())
            })
            .collect();
        for id in &ids {
            if self
                .pending
                .get(id)
                .is_some_and(|p| p.dispatched || p.unknown)
            {
                self.draining.insert(id.clone(), surface_id.into());
                self.pending.remove(id);
            } else {
                self.remove_pending(id);
            }
        }
        ids
    }
    fn remove_pending(&mut self, id: &str) {
        if let Some(p) = self.pending.remove(id) {
            if let Ok(p) = p.request.proposal() {
                if self.leases.get(&p.surface_id).is_some_and(|v| v == id) {
                    self.leases.remove(&p.surface_id);
                }
            }
        }
    }
    fn check(
        &self,
        r: &AdmissionRequest,
        now: u64,
        dispatch: bool,
    ) -> Result<Option<Refusal>, AdmissionError> {
        let p = r.proposal()?;
        if self.human_holds(&p.surface_id) || self.role_switches.contains_key(&p.surface_id) {
            return Ok(Some(Refusal::SurfaceNotAgentControlled));
        }
        let Some(s) = self.surfaces.get(&p.surface_id) else {
            return Ok(Some(Refusal::StaleFrame));
        };
        let Some(f) = &s.frame else {
            return Ok(Some(Refusal::StaleFrame));
        };
        if !s.agent_controlled || !s.live || s.owner != r.envelope.from {
            return Ok(Some(Refusal::SurfaceNotAgentControlled));
        }
        if s.refresh_after.is_some()
            || f.sha256 != p.based_on_frame.sha256
            || f.generation != p.based_on_frame.generation
        {
            return Ok(Some(Refusal::StaleFrame));
        }
        let conflict = self.leases.iter().any(|(sid, id)| {
            (sid == &p.surface_id
                || self
                    .surfaces
                    .get(sid)
                    .is_some_and(|other| other.display == s.display))
                && (!dispatch || id != &p.proposal_id)
        });
        if conflict || (dispatch && self.leases.get(&p.surface_id) != Some(&p.proposal_id)) {
            return Ok(Some(Refusal::LockedByOther));
        }
        if (!dispatch && self.remaining_budget == 0)
            || deadline(r).is_err()
            || deadline(r).is_ok_and(|d| now >= d)
            || now < r.received_ns
        {
            return Ok(Some(Refusal::BudgetExceeded));
        }
        if let ActionProposalAction::Case4(a) = &p.action {
            if a.ms > p.budget.max_ms {
                return Ok(Some(Refusal::BudgetExceeded));
            }
        }
        // [TARGET, unit decision] Scroll deltas must fit a signed 32-bit executor
        // input before reservation or dispatch; bounds are inclusive.
        if let ActionProposalAction::Case3(a) = &p.action {
            if i32::try_from(a.dx).is_err() || i32::try_from(a.dy).is_err() {
                return Ok(Some(Refusal::OutOfBounds));
            }
        }
        if matches!(
            p.action,
            ActionProposalAction::Case3(_) | ActionProposalAction::Case4(_)
        ) {
            return Ok(Some(Refusal::Policy));
        }
        if let ActionProposalAction::Case0(a) = &p.action {
            if a.x >= f.width || a.y >= f.height {
                return Ok(Some(Refusal::OutOfBounds));
            }
        }
        if let ActionProposalExpectation::Case0(e) = &p.expectation {
            let b = &e.bbox;
            if b.w == 0
                || b.h == 0
                || b.x.checked_add(b.w).is_none_or(|x| x > f.width)
                || b.y.checked_add(b.h).is_none_or(|y| y > f.height)
            {
                return Ok(Some(Refusal::OutOfBounds));
            }
        }
        if r.epoch != self.epoch || self.epoch == 0 || r.envelope.from.component != Component::Agent
        {
            return Ok(Some(Refusal::Policy));
        }
        if let ActionProposalExpectation::Case2(e) = &p.expectation {
            if e.min_tick > e.max_tick {
                return Ok(Some(Refusal::Policy));
            }
        }
        if let ActionProposalAction::Case5(a) = &p.action {
            let key = lane_key(r, p)?;
            if !s.allowed_verbs.contains(&a.verb)
                || (!dispatch
                    && (self
                        .lane_nonces
                        .get(&key)
                        .is_some_and(|n| n.contains(&a.payload.nonce))
                        || self
                            .lane_sequences
                            .get(&key)
                            .is_some_and(|seq| a.payload.seq <= *seq)))
            {
                return Ok(Some(Refusal::Policy));
            }
        }
        Ok(None)
    }
}
fn lane_key(r: &AdmissionRequest, p: &ActionProposal) -> Result<String, AdmissionError> {
    serde_json::to_string(&(&r.envelope.from, &p.surface_id))
        .map_err(|_| AdmissionError::InvalidInput)
}
fn deadline(r: &AdmissionRequest) -> Result<u64, AdmissionError> {
    r.proposal()?
        .budget
        .max_ms
        .checked_mul(1_000_000)
        .and_then(|n| r.received_ns.checked_add(n))
        .ok_or(AdmissionError::Overflow)
}
fn valid_surface_create_policy(request: &crate::wire::payload::SurfaceRequest) -> bool {
    use crate::wire::payload::SurfaceRequest;
    match request {
        SurfaceRequest::Case0(r) => {
            crate::catalog::CreateRequest::from_surface_request("surface-create", &r.params, 0)
                .is_ok()
        }
        SurfaceRequest::CreateNested(r) => {
            crate::catalog::CreateRequest::from_nested_surface_request("surface-create", &r.params)
                .is_ok()
        }
        _ => true,
    }
}
fn validate_frame(f: &Frame) -> Result<(), AdmissionError> {
    if f.generation == 0
        || f.width == 0
        || f.height == 0
        || f.sha256.len() != 64
        || !f
            .sha256
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        Err(AdmissionError::InvalidInput)
    } else {
        Ok(())
    }
}

/// [TARGET, unit decision] The serializer owns this handle; success follows
/// durable dependency publication and journal fsync, never merely a state plan.
pub struct Authority {
    state: CoreState,
    journal: crate::journal::Journal,
    delivery_fence: Option<DeliveryFence>,
}

struct DeliveryFence {
    lock: std::fs::File,
    session_dir: std::path::PathBuf,
}

struct DeliveryGuard<'a>(&'a std::fs::File);

impl Drop for DeliveryGuard<'_> {
    fn drop(&mut self) {
        let _ = self.0.unlock();
    }
}

impl Authority {
    pub fn create(
        state_dir: &std::path::Path,
        state: CoreState,
    ) -> Result<Self, crate::journal::JournalError> {
        let journal = crate::journal::Journal::create(state_dir, &state)?;
        Ok(Self {
            state,
            journal,
            delivery_fence: None,
        })
    }
    pub fn recover(
        path: &std::path::Path,
        root: &std::path::Path,
    ) -> Result<Self, crate::journal::JournalError> {
        let (journal, state) = crate::journal::Journal::recover(path, root)?;
        Ok(Self {
            state,
            journal,
            delivery_fence: None,
        })
    }
    pub(crate) fn bind_delivery_fence(
        &mut self,
        lock: std::fs::File,
        session_dir: std::path::PathBuf,
    ) {
        self.delivery_fence = Some(DeliveryFence { lock, session_dir });
    }

    pub(crate) fn has_delivery_fence(&self) -> bool {
        self.delivery_fence.is_some()
    }
    pub fn state(&self) -> &CoreState {
        &self.state
    }
    pub fn retain_witness(
        &mut self,
        bytes: &[u8],
    ) -> Result<crate::journal::Witness, crate::journal::JournalError> {
        self.journal.retain_witness(bytes)
    }
    pub fn retain_verified_witness(
        &mut self,
        sha256: &str,
        bytes: &[u8],
    ) -> Result<crate::journal::Witness, crate::journal::JournalError> {
        self.journal.retain_verified_witness(sha256, bytes)
    }
    pub fn retain_frame_witness(
        &mut self,
        sha256: &str,
        bytes: &[u8],
    ) -> Result<crate::journal::Witness, crate::journal::JournalError> {
        self.journal.retain_frame_witness(sha256, bytes)
    }
    pub fn flush_sync(&mut self) -> Result<(), crate::journal::JournalError> {
        self.journal.flush_sync()
    }
    pub fn admit(
        &mut self,
        request: AdmissionRequest,
        witnesses: Vec<crate::journal::Witness>,
    ) -> Result<crate::wire::payload::ActionVerdict, crate::journal::JournalError> {
        let proposal_id = request
            .proposal()
            .map_err(|_| crate::journal::JournalError::Invalid)?
            .proposal_id
            .clone();
        let out = self.apply_with_witnesses(Input::Propose(request), witnesses)?;
        let value = match out.reason {
            Some(reason) => {
                serde_json::json!({"schema":"action_verdict/v0.2","proposal_id":proposal_id,"decision":"refused","reason_code":reason,"core_seq":out.core_seq})
            }
            None => {
                serde_json::json!({"schema":"action_verdict/v0.2","proposal_id":proposal_id,"decision":"admitted","core_seq":out.core_seq})
            }
        };
        serde_json::from_value(value).map_err(|_| crate::journal::JournalError::Invalid)
    }
    pub fn apply(&mut self, input: Input) -> Result<Outcome, crate::journal::JournalError> {
        self.apply_with_witnesses(input, Vec::new())
    }
    pub fn apply_with_witnesses(
        &mut self,
        input: Input,
        witnesses: Vec<crate::journal::Witness>,
    ) -> Result<Outcome, crate::journal::JournalError> {
        use crate::journal::JournalError;

        // The guest relay reads the same journal while holding the slot's flock.
        // Frame records preserve input authority, so their background sync does
        // not need to hold this fence.
        let fence = self
            .delivery_fence
            .as_ref()
            .filter(|_| !matches!(input, Input::Frame { .. }));
        let _guard = if let Some(fence) = fence {
            fence.lock.lock().map_err(|_| JournalError::Io)?;
            Some(DeliveryGuard(&fence.lock))
        } else {
            None
        };
        let mut next = self.state.clone();
        let out = next.apply(&input).map_err(|_| JournalError::Invalid)?;
        let pending_switch = fence
            .filter(|_| out.reason.is_none() && matches!(input, Input::BeginRoleSwitch { .. }));
        if let Some(fence) = pending_switch {
            use std::os::unix::fs::OpenOptionsExt;
            // Until the switch is durable in the journal, even recovery from a
            // torn append must preserve the no-input state.
            std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .mode(0o600)
                .open(fence.session_dir.join("delivery-fence-pending"))
                .and_then(|file| file.sync_all())
                .and_then(|()| std::fs::File::open(&fence.session_dir)?.sync_all())
                .map_err(|_| JournalError::Io)?;
        }
        self.journal.append(&input, &out, &next, witnesses)?;
        self.state = next;
        if let Some(fence) = pending_switch {
            std::fs::remove_file(fence.session_dir.join("delivery-fence-pending"))
                .and_then(|()| std::fs::File::open(&fence.session_dir)?.sync_all())
                .map_err(|_| JournalError::Io)?;
        }
        Ok(out)
    }
}
