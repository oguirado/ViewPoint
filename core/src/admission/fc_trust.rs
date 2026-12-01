//! Pure trust and isolation selection over host-qualified candidate facts.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Origin {
    Operator,
    Model,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ProfileKind {
    HostLane,
    Docker,
    VirtualMachine,
    GuestLane,
    Tool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Isolation {
    SharedKernel,
    Vm,
    Wasm,
}

pub struct Requirements<'a> {
    pub origin: Origin,
    pub requested_kind: Option<ProfileKind>,
    pub required_isolation: Option<Isolation>,
    pub trust_domain: &'a str,
    pub web_input: bool,
    pub untrusted_input: bool,
    pub hostile_target: bool,
    pub request_digest: [u8; 32],
    pub authority_epoch: u64,
}

/// This record is obtained from the authenticated operator decision authority.
/// Request JSON has no path to set this record.
pub struct SharedKernelDecision {
    request_digest: [u8; 32],
    authority_epoch: u64,
}

impl SharedKernelDecision {
    pub fn from_authenticated_issuer(
        issuer: Origin,
        request_digest: [u8; 32],
        authority_epoch: u64,
    ) -> Option<Self> {
        (issuer == Origin::Operator && authority_epoch > 0).then_some(Self {
            request_digest,
            authority_epoch,
        })
    }
}

#[derive(Debug)]
pub struct Candidate<'a> {
    pub id: &'a str,
    pub kind: ProfileKind,
    pub isolation: Isolation,
    pub trust_domain: &'a str,
    pub qualified: bool,
}

#[derive(Debug, Eq, PartialEq)]
pub struct PolicyDenied;

impl PolicyDenied {
    pub const fn code(&self) -> &'static str {
        "policy_denied"
    }
}

pub fn select<'a>(
    requirements: &Requirements<'_>,
    decision: Option<&SharedKernelDecision>,
    candidates: &'a [Candidate<'a>],
    mut cost: impl FnMut(&Candidate<'_>) -> u64,
) -> Result<&'a Candidate<'a>, PolicyDenied> {
    let shared_kernel_authorized = requirements.origin == Origin::Operator
        && !requirements.web_input
        && !requirements.untrusted_input
        && decision.is_some_and(|row| {
            row.request_digest == requirements.request_digest
                && row.authority_epoch == requirements.authority_epoch
        });
    candidates
        .iter()
        .filter(|candidate| {
            candidate.qualified
                && candidate.trust_domain == requirements.trust_domain
                && requirements
                    .requested_kind
                    .is_none_or(|kind| kind == candidate.kind)
                && requirements
                    .required_isolation
                    .is_none_or(|isolation| isolation == candidate.isolation)
                && (!requirements.hostile_target || candidate.isolation == Isolation::Vm)
                && match candidate.kind {
                    ProfileKind::HostLane => false,
                    ProfileKind::Docker => {
                        shared_kernel_authorized && candidate.isolation == Isolation::SharedKernel
                    }
                    ProfileKind::VirtualMachine | ProfileKind::GuestLane => {
                        candidate.isolation == Isolation::Vm
                    }
                    ProfileKind::Tool => candidate.isolation == Isolation::Wasm,
                }
        })
        .min_by_key(|candidate| (cost(candidate), candidate.id))
        .ok_or(PolicyDenied)
}
