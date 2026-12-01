use super::fc_grant::*;
use super::fc_leases::*;
use super::fc_trust::*;
use ring::signature::{UnparsedPublicKey, ED25519};
use serde_json::Value;

const GRANT: &str = include_str!("admission_grant.json");
const PROFILE: &str = include_str!("capsule_profile.json");
const RECEIPT: &[u8] = include_bytes!("admission_receipt.json");
const NOW: u64 = 5_000;
const EXPIRY: u64 = 10_000;

struct RingEd25519;

impl Ed25519Verifier for RingEd25519 {
    fn verify_ed25519(&self, key: &[u8; 32], message: &[u8], signature: &[u8; 64]) -> bool {
        UnparsedPublicKey::new(&ED25519, key)
            .verify(message, signature)
            .is_ok()
    }
}

fn verifier() -> GrantVerifier<'static, RingEd25519> {
    let hex = "a4e458c5b42e1c07f14bb515b16f3510a0bd10f6d8fb367eb64241eb6b5ae1cc";
    let public_key = std::array::from_fn(|index| {
        u8::from_str_radix(&hex[index * 2..index * 2 + 2], 16).unwrap()
    });
    GrantVerifier {
        tools_pin: ToolsPin {
            issuer: "tools",
            key_id: "fc-c-final-test-tools",
            audience_host_id: "example-host",
            public_key,
        },
        crypto: RingEd25519,
        max_grant_ttl_ns: 9_000,
    }
}

fn binding() -> ExpectedBinding<'static> {
    ExpectedBinding {
        host_id: "example-host",
        boot_id: "63818dba-e7b3-4782-92e1-ac77d82d248a",
        principal_id: "example-principal",
        slot_id: "example-slot",
        lease_id: "example-lease",
        attempt_id: "example-attempt",
        epoch: 17,
        backend: Backend::Firecracker,
        admission_request_id: "example-admit",
        requested_ram_bytes: 536_870_912,
    }
}

fn evidence() -> AdmissionEvidence<'static> {
    AdmissionEvidence {
        receipt_id: "example-admission",
        receipt_bytes: RECEIPT,
        request_id: "example-admit",
        attempt_id: "example-attempt",
        decision: LedgerDecision::Admitted,
    }
}

fn verify(
    raw: &str,
    profile: &str,
    expected: &ExpectedBinding<'_>,
    now_ns: u64,
) -> Result<VerifiedGrant, Refusal> {
    verifier().verify(Some(raw), profile, expected, Some(&evidence()), now_ns)
}

fn refused<T: std::fmt::Debug>(result: Result<T, Refusal>, expected: Refusal) {
    assert_eq!(result.unwrap_err(), expected);
    println!("{}", expected.code());
}

#[test]
fn frozen_grant_is_accepted() {
    let grant = verify(GRANT, PROFILE, &binding(), NOW).unwrap();
    assert_eq!(grant.attempt_id, "example-attempt");
    println!("accepted {}", grant.attempt_id);
}

#[test]
fn jcs_and_duplicate_keys() {
    let compact = |json| serde_json::from_str::<Value>(json).unwrap().to_string();
    verify(&compact(GRANT), &compact(PROFILE), &binding(), NOW).unwrap();
    let alternate_integer = GRANT.replace("\"epoch\": 17", "\"epoch\": 1.7e1");
    assert_ne!(GRANT, alternate_integer);
    verify(&alternate_integer, PROFILE, &binding(), NOW).unwrap();
    println!("reordered keys and an equivalent safe integer verified");

    let dup = GRANT.replace(
        "\"iss\": \"tools\",",
        "\"iss\": \"tools\", \"\\u0069ss\": \"tools\",",
    );
    assert_ne!(GRANT, dup);
    refused(
        verify(&dup, PROFILE, &binding(), NOW),
        Refusal::GrantInvalid,
    );
    let dup = PROFILE.replace("\"vcpu\": 1,", "\"vcpu\": 1, \"vcpu\": 1,");
    assert_ne!(PROFILE, dup);
    refused(
        verify(GRANT, &dup, &binding(), NOW),
        Refusal::InvalidRequest,
    );
}

#[test]
fn tampered_signature_role_and_payload_are_refused() {
    for changed in [
        GRANT.replace("6QVim", "7QVim"),
        GRANT.replace("\"tools\"", "\"main\""),
        GRANT.replace("operator_interactive", "background"),
    ] {
        assert_ne!(GRANT, changed);
        refused(
            verify(&changed, PROFILE, &binding(), NOW),
            Refusal::GrantInvalid,
        );
    }
    let mut wrong_key = verifier();
    wrong_key.tools_pin.public_key[0] ^= 1;
    refused(
        wrong_key.verify(Some(GRANT), PROFILE, &binding(), Some(&evidence()), NOW),
        Refusal::GrantInvalid,
    );
}

#[test]
fn expiry_boundary_and_binding_refusals() {
    for now in [1_000, EXPIRY - 1] {
        verify(GRANT, PROFILE, &binding(), now).unwrap();
        println!("accepted at {now}");
    }
    for now in [999, EXPIRY, EXPIRY + 1] {
        print!("now={now}: ");
        refused(
            verify(GRANT, PROFILE, &binding(), now),
            Refusal::GrantExpired,
        );
    }
    for (name, changed) in [
        (
            "boot_id",
            ExpectedBinding {
                boot_id: "63818dba-e7b3-4782-92e1-ac77d82d248b",
                ..binding()
            },
        ),
        (
            "backend",
            ExpectedBinding {
                backend: Backend::Docker,
                ..binding()
            },
        ),
        (
            "principal",
            ExpectedBinding {
                principal_id: "other-principal",
                ..binding()
            },
        ),
        (
            "attempt",
            ExpectedBinding {
                attempt_id: "other-attempt",
                ..binding()
            },
        ),
        (
            "ram",
            ExpectedBinding {
                requested_ram_bytes: binding().requested_ram_bytes + 1,
                ..binding()
            },
        ),
    ] {
        print!("{name}: ");
        refused(
            verify(GRANT, PROFILE, &changed, NOW),
            Refusal::GrantMismatch,
        );
    }
    let changed = PROFILE.replace("example-domain", "changed-domain");
    assert_ne!(PROFILE, changed);
    print!("profile hash: ");
    refused(
        verify(GRANT, &changed, &binding(), NOW),
        Refusal::GrantMismatch,
    );
    let old = ExpectedBinding {
        epoch: binding().epoch + 1,
        ..binding()
    };
    refused(verify(GRANT, PROFILE, &old, NOW), Refusal::StaleEpoch);
}

#[test]
fn receipt_and_authoritative_decision_are_required() {
    let check = |grant, evidence| verifier().verify(grant, PROFILE, &binding(), evidence, NOW);
    let admitted = evidence();
    refused(check(None, Some(&admitted)), Refusal::GrantRequired);
    refused(check(Some(GRANT), None), Refusal::GrantUnavailable);
    let wrong_receipt = AdmissionEvidence {
        receipt_bytes: b"altered",
        ..evidence()
    };
    let denied = AdmissionEvidence {
        decision: LedgerDecision::Refused,
        ..evidence()
    };
    for invalid in [&wrong_receipt, &denied] {
        refused(check(Some(GRANT), Some(invalid)), Refusal::GrantInvalid);
    }
}

#[test]
fn create_replay_and_conflicts() {
    let grant = verify(GRANT, PROFILE, &binding(), NOW).unwrap();
    let mut journal = CreateJournal::default();
    let mut record = |id, digest, now| journal.record(id, digest, &grant, binding().epoch, now);
    assert_eq!(
        record("boot-create", [1; 32], NOW),
        Ok(CreateResult::Recorded("example-attempt".into()))
    );
    assert_eq!(
        record("boot-create", [1; 32], NOW),
        Ok(CreateResult::Replay("example-attempt".into()))
    );
    println!("first request recorded; identical retry returned example-attempt");
    refused(
        record("boot-create", [2; 32], NOW),
        Refusal::RequestIdConflict,
    );
    refused(
        record("second-create", [1; 32], NOW),
        Refusal::LeaseConflict,
    );

    let mut fresh = CreateJournal::default();
    refused(
        fresh.record("boot-create", [1; 32], &grant, binding().epoch, EXPIRY),
        Refusal::GrantExpired,
    );
}

fn requirements(origin: Origin) -> Requirements<'static> {
    Requirements {
        origin,
        requested_kind: None,
        required_isolation: None,
        trust_domain: "example-domain",
        web_input: false,
        untrusted_input: false,
        hostile_target: false,
        request_digest: [1; 32],
        authority_epoch: 17,
    }
}

fn candidate(id: &'static str, kind: ProfileKind, isolation: Isolation) -> Candidate<'static> {
    Candidate {
        id,
        kind,
        isolation,
        trust_domain: "example-domain",
        qualified: true,
    }
}

fn operator_decision() -> SharedKernelDecision {
    SharedKernelDecision::from_authenticated_issuer(Origin::Operator, [1; 32], 17).unwrap()
}

#[test]
fn isolation_before_cost() {
    let mut request = requirements(Origin::Model);
    request.required_isolation = Some(Isolation::Vm);
    let candidates = [
        candidate("docker", ProfileKind::Docker, Isolation::SharedKernel),
        candidate("wasm", ProfileKind::Tool, Isolation::Wasm),
        Candidate {
            qualified: false,
            ..candidate("unproved", ProfileKind::VirtualMachine, Isolation::Vm)
        },
        Candidate {
            trust_domain: "other-domain",
            ..candidate("foreign", ProfileKind::VirtualMachine, Isolation::Vm)
        },
        candidate("vm", ProfileKind::VirtualMachine, Isolation::Vm),
        candidate("guest-lane", ProfileKind::GuestLane, Isolation::Vm),
    ];
    let mut priced = Vec::new();
    let chosen = select(
        &request,
        Some(&operator_decision()),
        &candidates,
        |candidate| {
            priced.push(candidate.id.to_owned());
            match candidate.id {
                "vm" => 9,
                "guest-lane" => 3,
                _ => 0,
            }
        },
    )
    .unwrap();
    assert_eq!(priced, ["vm", "guest-lane"]);
    assert_eq!(chosen.id, "guest-lane");
    println!("priced {priced:?}; selected {}", chosen.id);
}

#[test]
fn model_docker_host_lane_and_forged_override_are_denied() {
    use Isolation::SharedKernel;
    use ProfileKind::{Docker, HostLane};

    let candidates = [
        candidate("docker", Docker, SharedKernel),
        candidate("host_lane", HostLane, SharedKernel),
    ];
    for kind in [Docker, HostLane] {
        let request = Requirements {
            requested_kind: Some(kind),
            ..requirements(Origin::Model)
        };
        let denial = select(&request, Some(&operator_decision()), &candidates, |_| {
            panic!("disallowed profile was priced")
        })
        .unwrap_err();
        assert_eq!(denial.code(), "policy_denied");
        println!("model {kind:?}: {}", denial.code());
    }
    let operator = requirements(Origin::Operator);
    let forged = SharedKernelDecision::from_authenticated_issuer(Origin::Model, [1; 32], 17);
    assert!(forged.is_none());
    let wrong_digest =
        SharedKernelDecision::from_authenticated_issuer(Origin::Operator, [2; 32], 17);
    let stale_epoch =
        SharedKernelDecision::from_authenticated_issuer(Origin::Operator, [1; 32], 16);
    for proof in [forged.as_ref(), wrong_digest.as_ref(), stale_epoch.as_ref()] {
        let denial = select(&operator, proof, &candidates, |_| {
            panic!("disallowed profile was priced")
        })
        .unwrap_err();
        assert_eq!(denial.code(), "policy_denied");
        println!("absent or unbound shared_kernel_ok: {}", denial.code());
    }
    let chosen = select(
        &operator,
        Some(&operator_decision()),
        &candidates,
        |candidate| {
            assert_eq!(candidate.id, "docker");
            3
        },
    )
    .unwrap();
    assert_eq!(chosen.id, "docker");
    println!("bound operator decision selected docker");
}

fn leases() -> LeaseSet {
    LeaseSet::new(
        Workload {
            id: "fixture".into(),
            incarnation: 1,
        },
        1,
    )
    .unwrap()
}

fn all_domains() -> [Domain; 4] {
    [
        Domain::Pty("pty-1".into()),
        Domain::FsSubtree("/fixture".into()),
        Domain::Sysadmin,
        Domain::Lifecycle,
    ]
}

#[derive(Clone, Default)]
struct FakeActuator {
    effects: usize,
}

impl FakeActuator {
    fn dispatch(
        &mut self,
        leases: &LeaseSet,
        token: &LeaseToken,
        holder: &str,
        domains: &[Domain],
        now: u64,
    ) -> Result<(), Refusal> {
        leases.fence(token, holder, domains, now)?;
        self.effects += 1;
        Ok(())
    }
}

#[test]
fn atomic_set_overlap_and_actuator_fencing() {
    let mut book = leases();
    let domains = all_domains();
    let pty = book.acquire("a", 1, &domains[..1], 0, 9).unwrap();
    refused(book.acquire("b", 1, &domains, 1, 9), Refusal::LeaseConflict);
    let remainder = book.acquire("b", 1, &domains[1..], 1, 9).unwrap();
    println!("after rejected complete acquisition, another holder acquired its untouched domains");
    let child = Domain::FsSubtree("/fixture/child".into());
    refused(
        book.acquire("a", 1, std::slice::from_ref(&child), 1, 9),
        Refusal::LeaseConflict,
    );
    let disjoint = Domain::FsSubtree("/fixture-other".into());
    let disjoint_token = book.acquire("a", 1, &[disjoint], 1, 9).unwrap();
    book.release(&disjoint_token).unwrap();
    let mut fake = FakeActuator::default();
    fake.dispatch(&book, &remainder, "b", &[child], 2).unwrap();
    refused(
        fake.dispatch(&book, &remainder, "a", &domains[1..], 2),
        Refusal::DomainLeaseRequired,
    );
    book.release(&pty).unwrap();
    let full = book.acquire("a", 1, &domains, 9, 12).unwrap();
    fake.dispatch(&book, &full, "a", &domains, 9).unwrap();
    refused(
        fake.dispatch(&book, &remainder, "b", &domains[1..], 9),
        Refusal::DomainLeaseRequired,
    );
    book.advance_epoch(2).unwrap();
    refused(book.fence(&full, "a", &domains, 10), Refusal::StaleEpoch);
    refused(book.release(&full), Refusal::StaleEpoch);
    let replacement = book.acquire("b", 2, &domains, 10, 12).unwrap();
    fake.dispatch(&book, &replacement, "b", &domains, 10)
        .unwrap();
    book.release(&replacement).unwrap();
    let reacquired = book.acquire("b", 2, &domains, 10, 12).unwrap();
    refused(book.release(&replacement), Refusal::DomainLeaseRequired);
    book.fence(&reacquired, "b", &domains, 10).unwrap();
    assert_eq!(fake.effects, 3);
    println!("three authorized fake effects; old settlement and releases fenced");
}

#[derive(Clone)]
struct Schedule {
    book: LeaseSet,
    tokens: [Option<LeaseToken>; 4],
    actuator: FakeActuator,
    done: u16,
    epoch: u64,
}

const ACTORS: [(&str, u64); 4] = [("a", 1), ("b", 1), ("a", 2), ("b", 2)];
const ADVANCE: usize = 8;
const ALL_DONE: u16 = (1 << (ADVANCE + 1)) - 1;

fn explore(schedule: Schedule, domains: &[Domain]) -> usize {
    if schedule.done == ALL_DONE {
        return 1;
    }
    let mut complete = 0;
    for step in 0..=ADVANCE {
        if schedule.done & (1 << step) != 0
            || (step % 2 == 1 && schedule.done & (1 << (step - 1)) == 0)
        {
            continue;
        }
        let mut next = schedule.clone();
        next.done |= 1 << step;
        if step == ADVANCE {
            next.book.advance_epoch(2).unwrap();
            next.epoch = 2;
        } else {
            let index = step / 2;
            let (holder, expected_epoch) = ACTORS[index];
            if step % 2 == 0 {
                let result = next.book.acquire(holder, expected_epoch, domains, 0, 9);
                if expected_epoch != next.epoch {
                    assert_eq!(result, Err(Refusal::StaleEpoch));
                } else if schedule
                    .tokens
                    .iter()
                    .enumerate()
                    .any(|(other, token)| token.is_some() && ACTORS[other].1 == expected_epoch)
                {
                    assert_eq!(result, Err(Refusal::LeaseConflict));
                } else {
                    next.tokens[index] = Some(result.unwrap());
                }
            } else if let Some(token) = &next.tokens[index] {
                let result = next
                    .actuator
                    .dispatch(&next.book, token, holder, domains, 0);
                assert_eq!(
                    result,
                    if expected_epoch == next.epoch {
                        Ok(())
                    } else {
                        Err(Refusal::StaleEpoch)
                    }
                );
            }
        }
        let holders = next
            .tokens
            .iter()
            .enumerate()
            .filter(|(index, token)| {
                token.as_ref().is_some_and(|token| {
                    next.book.fence(token, ACTORS[*index].0, domains, 0).is_ok()
                })
            })
            .count();
        assert!(holders <= 1, "double holder at mask {}", next.done);
        complete += explore(next, domains);
    }
    complete
}

#[test]
fn exhaustive_two_holders_two_epochs() {
    let start = Schedule {
        book: leases(),
        tokens: std::array::from_fn(|_| None),
        actuator: FakeActuator::default(),
        done: 0,
        epoch: 1,
    };
    let schedules = explore(start, &all_domains());
    assert_eq!(schedules, 22_680);
    println!("{schedules} complete schedules; no double holder");
}
