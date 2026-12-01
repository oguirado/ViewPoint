//! In-memory lease and create-replay model for one workload incarnation.

use super::fc_grant::{Refusal, VerifiedGrant};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum Domain {
    Pty(String),
    FsSubtree(String),
    Sysadmin,
    Lifecycle,
}

impl Domain {
    fn valid(&self) -> bool {
        match self {
            Self::Pty(id) => !id.is_empty() && !id.contains('\0'),
            Self::FsSubtree(path) => {
                path == "/"
                    || path.strip_prefix('/').is_some_and(|tail| {
                        tail.split('/')
                            .all(|part| !matches!(part, "" | "." | "..") && !part.contains('\0'))
                    })
            }
            _ => true,
        }
    }

    fn overlaps(&self, other: &Self) -> bool {
        match (self, other) {
            (Self::FsSubtree(left), Self::FsSubtree(right)) => {
                left == right || ancestor(left, right) || ancestor(right, left)
            }
            _ => self == other,
        }
    }

    fn covers(&self, requested: &Self) -> bool {
        match (self, requested) {
            (Self::FsSubtree(root), Self::FsSubtree(path)) => root == path || ancestor(root, path),
            _ => self == requested,
        }
    }
}

fn ancestor(root: &str, path: &str) -> bool {
    root == "/"
        || path
            .strip_prefix(root)
            .is_some_and(|rest| rest.starts_with('/'))
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct Workload {
    pub id: String,
    pub incarnation: u64,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LeaseToken {
    workload: Workload,
    holder: String,
    epoch: u64,
    serial: u64,
    expires_ns: u64,
    domains: Vec<Domain>,
}

#[derive(Debug)]
#[cfg_attr(test, derive(Clone))]
pub struct LeaseSet {
    workload: Workload,
    epoch: u64,
    next_serial: u64,
    active: Vec<LeaseToken>,
}

impl LeaseSet {
    pub fn new(workload: Workload, epoch: u64) -> Result<Self, Refusal> {
        if workload.id.is_empty() || workload.incarnation == 0 || epoch == 0 {
            return Err(Refusal::InvalidRequest);
        }
        Ok(Self {
            workload,
            epoch,
            next_serial: 0,
            active: Vec::new(),
        })
    }

    /// Use host-canonical domain IDs. This model has no filesystem or actuator access.
    pub fn acquire(
        &mut self,
        holder: &str,
        epoch: u64,
        domains: &[Domain],
        now_ns: u64,
        expires_ns: u64,
    ) -> Result<LeaseToken, Refusal> {
        if epoch != self.epoch {
            return Err(Refusal::StaleEpoch);
        }
        if holder.is_empty()
            || domains.is_empty()
            || expires_ns <= now_ns
            || !domains.iter().all(Domain::valid)
        {
            return Err(Refusal::InvalidRequest);
        }
        let domains: Vec<_> = domains
            .iter()
            .cloned()
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        if self.active.iter().any(|lease| {
            now_ns < lease.expires_ns
                && domains
                    .iter()
                    .any(|domain| lease.domains.iter().any(|held| held.overlaps(domain)))
        }) {
            return Err(Refusal::LeaseConflict);
        }
        let serial = self
            .next_serial
            .checked_add(1)
            .ok_or(Refusal::LeaseConflict)?;
        let lease = LeaseToken {
            workload: self.workload.clone(),
            holder: holder.to_owned(),
            epoch,
            serial,
            expires_ns,
            domains,
        };
        self.active.retain(|lease| now_ns < lease.expires_ns);
        self.active.push(lease.clone());
        self.next_serial = serial;
        Ok(lease)
    }

    pub fn advance_epoch(&mut self, epoch: u64) -> Result<(), Refusal> {
        if epoch <= self.epoch {
            return Err(Refusal::StaleEpoch);
        }
        self.epoch = epoch;
        self.active.clear();
        Ok(())
    }

    pub fn release(&mut self, token: &LeaseToken) -> Result<(), Refusal> {
        if token.epoch != self.epoch {
            return Err(Refusal::StaleEpoch);
        }
        let index = self
            .active
            .iter()
            .position(|entry| entry == token)
            .ok_or(Refusal::DomainLeaseRequired)?;
        self.active.swap_remove(index);
        Ok(())
    }

    /// Check the current token at the actuator and again when settling the result.
    pub fn fence(
        &self,
        token: &LeaseToken,
        holder: &str,
        domains: &[Domain],
        now_ns: u64,
    ) -> Result<(), Refusal> {
        if token.epoch != self.epoch {
            return Err(Refusal::StaleEpoch);
        }
        if token.holder != holder
            || now_ns >= token.expires_ns
            || !self.active.contains(token)
            || domains.is_empty()
            || !domains.iter().all(|domain| {
                domain.valid() && token.domains.iter().any(|held| held.covers(domain))
            })
        {
            return Err(Refusal::DomainLeaseRequired);
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
struct RequestKey {
    host_id: String,
    boot_id: String,
    principal_id: String,
    request_id: String,
}

#[derive(Clone, Debug, Eq, Ord, PartialEq, PartialOrd)]
struct ClaimKey {
    host_id: String,
    boot_id: String,
    slot_id: String,
    lease_id: String,
    epoch: u64,
}

struct RecordedCreate {
    claim: ClaimKey,
    digest: [u8; 32],
    attempt_id: String,
}

#[derive(Debug, Eq, PartialEq)]
pub enum CreateResult {
    Recorded(String),
    Replay(String),
}

/// Slice model for the atomic decision. The live durable Tools transaction is separate.
#[derive(Default)]
pub struct CreateJournal {
    requests: BTreeMap<RequestKey, RecordedCreate>,
    claimed: BTreeSet<ClaimKey>,
}

impl CreateJournal {
    pub fn record(
        &mut self,
        boot_request_id: &str,
        canonical_request_sha256: [u8; 32],
        grant: &VerifiedGrant,
        current_epoch: u64,
        now_ns: u64,
    ) -> Result<CreateResult, Refusal> {
        if boot_request_id.is_empty() {
            return Err(Refusal::InvalidRequest);
        }
        if grant.epoch != current_epoch {
            return Err(Refusal::StaleEpoch);
        }
        let key = RequestKey {
            host_id: grant.host_id.clone(),
            boot_id: grant.boot_id.clone(),
            principal_id: grant.principal_id.clone(),
            request_id: boot_request_id.to_owned(),
        };
        let claim = ClaimKey {
            host_id: grant.host_id.clone(),
            boot_id: grant.boot_id.clone(),
            slot_id: grant.slot_id.clone(),
            lease_id: grant.lease_id.clone(),
            epoch: grant.epoch,
        };
        if let Some(prior) = self.requests.get(&key) {
            return if prior.digest == canonical_request_sha256
                && prior.claim == claim
                && prior.attempt_id == grant.attempt_id
            {
                Ok(CreateResult::Replay(prior.attempt_id.clone()))
            } else {
                Err(Refusal::RequestIdConflict)
            };
        }
        if !(grant.issued_ns..grant.expires_ns).contains(&now_ns) {
            return Err(Refusal::GrantExpired);
        }
        if !self.claimed.insert(claim.clone()) {
            return Err(Refusal::LeaseConflict);
        }
        self.requests.insert(
            key,
            RecordedCreate {
                claim,
                digest: canonical_request_sha256,
                attempt_id: grant.attempt_id.clone(),
            },
        );
        Ok(CreateResult::Recorded(grant.attempt_id.clone()))
    }
}
