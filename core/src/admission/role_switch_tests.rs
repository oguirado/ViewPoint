use super::*;

fn fixture() -> CoreState {
    let mut s = CoreState::new("switch-session", 20).unwrap();
    s.surfaces.insert(
        "browser".into(),
        Surface {
            display: ":199".into(),
            owner: Endpoint {
                component: crate::wire::Component::Agent,
                instance: "agent".into(),
            },
            agent_controlled: false,
            live: true,
            frame: None,
            refresh_after: None,
            allowed_verbs: vec![],
        },
    );
    s.human_roles.insert("browser".into());
    s
}
fn begin(id: &str, human: bool) -> Input {
    Input::BeginRoleSwitch {
        sender: Endpoint {
            component: crate::wire::Component::Ui,
            instance: "ui".into(),
        },
        request_id: id.into(),
        surface_id: "browser".into(),
        human,
        fenced: false,
    }
}
fn finish(id: &str, success: bool) -> Input {
    Input::FinishRoleSwitch {
        request_id: id.into(),
        surface_id: "browser".into(),
        success,
    }
}

#[test]
fn role_switch_keeps_legacy_role_fences_until_correlated_confirmation() {
    let mut s = fixture();
    assert_eq!(
        s.apply(&Input::ReleaseControl {
            surface_id: "browser".into()
        })
        .unwrap()
        .reason,
        Some(Refusal::Policy)
    );
    assert!(s.apply(&begin("a", false)).unwrap().reason.is_none());
    assert!(!s.surfaces["browser"].agent_controlled);
    assert!(s.human_roles.contains("browser"));
    assert_eq!(
        s.apply(&finish("other", true)).unwrap().reason,
        Some(Refusal::Policy)
    );
    assert!(s.apply(&finish("a", true)).unwrap().reason.is_none());
    assert!(s.surfaces["browser"].agent_controlled);
    assert!(!s.human_roles.contains("browser"));
    assert!(s.surfaces["browser"].refresh_after.is_some());
    assert!(s.apply(&begin("b", true)).unwrap().reason.is_none());
    assert!(s.apply(&finish("b", true)).unwrap().reason.is_none());
    assert!(!s.surfaces["browser"].agent_controlled);
    assert!(s.human_roles.contains("browser"));
    assert_eq!(
        s.apply(&Input::ReleaseControl {
            surface_id: "browser".into()
        })
        .unwrap()
        .reason,
        Some(Refusal::Policy)
    );
}

#[test]
fn role_switch_refuses_busy_and_non_ui_requests_and_rolls_back_known_refusal() {
    let mut s = fixture();
    s.leases.insert("browser".into(), "pending".into());
    assert_eq!(
        s.apply(&begin("a", false)).unwrap().reason,
        Some(Refusal::Policy)
    );
    s.leases.clear();
    let mut request = begin("a", false);
    if let Input::BeginRoleSwitch { sender, .. } = &mut request {
        sender.component = crate::wire::Component::Agent;
    }
    assert_eq!(s.apply(&request).unwrap().reason, Some(Refusal::Policy));
    assert!(s.apply(&begin("b", false)).unwrap().reason.is_none());
    assert!(s.apply(&finish("b", false)).unwrap().reason.is_none());
    assert!(s.human_roles.contains("browser"));
    assert!(!s.surfaces["browser"].agent_controlled);
    assert!(s.role_switches.is_empty());
}

#[test]
fn role_switch_remains_available_both_ways_at_zero_action_budget() {
    let mut s = fixture();
    s.remaining_budget = 0;
    assert!(s.apply(&begin("agent", false)).unwrap().reason.is_none());
    assert!(s.apply(&finish("agent", true)).unwrap().reason.is_none());
    assert!(s.surfaces["browser"].agent_controlled);
    assert!(s.apply(&begin("human", true)).unwrap().reason.is_none());
    assert!(s.apply(&finish("human", true)).unwrap().reason.is_none());
    assert!(!s.surfaces["browser"].agent_controlled);
    assert!(s.human_roles.contains("browser"));
    assert_eq!(s.remaining_budget, 0);
}

const DESK_PROPOSAL: &str = r#"{"schema":"envelope/v0.2","msg_id":"message-demo","ts_ns":1000000,"from":{"component":"agent","instance":"agent-demo"},"to":{"component":"core","instance":"core-demo"},"session_id":"switch-session","seq":1,"nonce":"nonce-demo","body":{"schema":"action_proposal/v0.2","proposal_id":"proposal-demo","surface_id":"browser","based_on_frame":{"sha256":"0000000000000000000000000000000000000000000000000000000000000000","generation":1},"action":{"type":"click","x":20,"y":30,"button":"left"},"expectation":{"type":"changed_region","bbox":{"x":10,"y":20,"w":80,"h":30}},"budget":{"max_ms":1000,"max_retries":1}}}"#;

fn desk_request(epoch: u64) -> AdmissionRequest {
    AdmissionRequest::decode(
        DESK_PROPOSAL,
        &Endpoint {
            component: crate::wire::Component::Agent,
            instance: "agent-demo".into(),
        },
        "switch-session",
        epoch,
        0,
    )
    .unwrap()
}

fn agent_owned_frame() -> (Endpoint, Frame) {
    (
        Endpoint {
            component: crate::wire::Component::Agent,
            instance: "agent-demo".into(),
        },
        Frame {
            sha256: "0".repeat(64),
            generation: 1,
            width: 1280,
            height: 900,
        },
    )
}

#[test]
fn an_operator_held_surface_refuses_an_agent_proposal_with_the_surface_code() {
    let (owner, frame) = agent_owned_frame();
    let mut held = fixture();
    held.epoch = 1;
    {
        let surface = held.surfaces.get_mut("browser").unwrap();
        surface.owner = owner.clone();
        surface.frame = Some(frame.clone());
    }
    // The surface is held by the operator: the refusal names that, not POLICY.
    assert!(held.human_roles.contains("browser"));
    assert_eq!(
        held.apply(&Input::Propose(desk_request(held.epoch)))
            .unwrap()
            .reason,
        Some(Refusal::SurfaceNotAgentControlled)
    );

    // Negative control: the same proposal on an agent-controlled surface admits.
    let mut open = fixture();
    open.epoch = 1;
    open.human_roles.clear();
    {
        let surface = open.surfaces.get_mut("browser").unwrap();
        surface.owner = owner;
        surface.frame = Some(frame);
        surface.agent_controlled = true;
    }
    assert_eq!(
        open.apply(&Input::Propose(desk_request(open.epoch)))
            .unwrap()
            .reason,
        None
    );
}
