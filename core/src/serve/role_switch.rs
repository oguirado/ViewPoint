use super::*;
use crate::wire::role_switch::{RoleSwitchRequest, RoleSwitchResult};
use std::io::Write;

pub(super) fn open_desk_delivery_fence(path: &Path, root: &Path, uid: u32) -> Result<fs::File> {
    if !path.is_absolute() || path.canonicalize()? != path {
        return Err(invalid("invalid desk delivery fence path"));
    }
    let lock = fs::OpenOptions::new()
        .read(true)
        .write(true)
        .custom_flags(frame_open_flags()?)
        .open(path)?;
    let metadata = lock.metadata()?;
    if !metadata.is_file() || metadata.uid() != uid || metadata.mode() & 0o077 != 0 {
        return Err(invalid("invalid desk delivery fence file"));
    }
    lock.lock()?;
    let mut binding = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .mode(0o600)
        .custom_flags(frame_open_flags()?)
        .open(root.join("delivery-fence-bound"))?;
    writeln!(binding, "{}:{}", metadata.dev(), metadata.ino())?;
    binding.sync_all()?;
    fs::File::open(root)?.sync_all()?;
    lock.unlock()?;
    Ok(lock)
}

impl Server {
    pub(super) fn role_switch_request(
        &mut self,
        now: u64,
        env: &Envelope,
        request: &RoleSwitchRequest,
        boundary: Witness,
    ) -> Result<()> {
        let value = &request.0;
        let sid = value["surface_id"]
            .as_str()
            .ok_or_else(|| invalid("surface required"))?;
        let request_id = value["request_id"]
            .as_str()
            .ok_or_else(|| invalid("request required"))?;
        let human = value["role"] == "human";
        if request_id != env.msg_id {
            return self.role_switch_refusal(
                now,
                env,
                request,
                "CAPSULE_MODE_REQUEST_INVALID",
                boundary,
            );
        }
        let fenced = self.authority.has_delivery_fence();
        let held = self.authority.state().human_holds(sid);
        let available = self.tool_state.surfaces.get(sid).is_some_and(|s| {
            let kind = s["kind"].as_str();
            // A desk revokes the current agent lease under its slot fence, and
            // releases it back the same way once the operator holds it.
            let desk_switch = kind == Some("vm") && fenced && (human || held);
            (matches!(kind, Some("browser" | "desktop_capsule")) || desk_switch)
                && s["state"] == "active"
        }) && !self.human_inputs.values().any(|h| h.surface_id == sid);
        let daemon = self
            .config
            .peers
            .iter()
            .find(|p| p.endpoint.component == Component::Daemon)
            .map(|p| p.endpoint.clone())
            .ok_or_else(|| invalid("no daemon"))?;
        if !available || !self.connections.contains_key(&daemon) {
            return self.role_switch_refusal(
                now,
                env,
                request,
                "CAPSULE_MODE_UNAVAILABLE",
                boundary,
            );
        }
        // B5's authority holds the delivery fence until this no-input state
        // is durable. Guest input commits and replacement use that same flock.
        let out = self.authority.apply_with_witnesses(
            Input::BeginRoleSwitch {
                sender: env.from.clone(),
                request_id: request_id.into(),
                surface_id: sid.into(),
                human,
                fenced,
            },
            vec![boundary],
        )?;
        if out.reason.is_some() {
            let result = serde_json::from_value(
                serde_json::json!({"schema":"metaviewer.role_switch_result/v0.3","request_id":request_id,"surface_id":sid,"role":value["role"],"ok":false,"code":"CAPSULE_MODE_BUSY"}),
            )?;
            return self.send_at(now, &env.from, Command::RoleSwitchResult(Box::new(result)));
        }
        self.tool_state.clear_surface_ground_truth(sid);
        if !out.cancelled.is_empty() {
            self.notify_cancellations_at(now, &out.cancelled, out.core_seq)?;
        }
        // A failed send leaves the durable no-input fence intact.
        self.send_at(
            now,
            &daemon,
            Command::RoleSwitchRequest(Box::new(request.clone())),
        )
    }

    fn role_switch_refusal(
        &mut self,
        now: u64,
        env: &Envelope,
        request: &RoleSwitchRequest,
        code: &str,
        boundary: Witness,
    ) -> Result<()> {
        self.authority.apply_with_witnesses(
            Input::Refuse {
                reason: Refusal::Policy,
            },
            vec![boundary],
        )?;
        let value = &request.0;
        let result = serde_json::from_value(
            serde_json::json!({"schema":"metaviewer.role_switch_result/v0.3","request_id":value["request_id"],"surface_id":value["surface_id"],"role":value["role"],"ok":false,"code":code}),
        )?;
        self.send_at(now, &env.from, Command::RoleSwitchResult(Box::new(result)))
    }

    pub(super) fn role_switch_result(
        &mut self,
        now: u64,
        env: &Envelope,
        result: &RoleSwitchResult,
        boundary: Witness,
    ) -> Result<()> {
        let value = &result.0;
        let sid = value["surface_id"]
            .as_str()
            .ok_or_else(|| invalid("surface required"))?;
        let request_id = value["request_id"]
            .as_str()
            .ok_or_else(|| invalid("request required"))?;
        let Some(pending) = self.authority.state().role_switches.get(sid).cloned() else {
            return self.unsupported_at(now, env, boundary);
        };
        if pending.request_id != request_id || pending.human != (value["role"] == "human") {
            return self.unsupported_at(now, env, boundary);
        }
        let success = value["ok"] == true;
        if success {
            let expected = if pending.human { "human" } else { "agent" };
            let Some(surface) = self.role_switch_surfaces.get(sid) else {
                return self.unsupported_at(now, env, boundary);
            };
            let changed = serde_json::to_value(surface)?;
            let Some(mut original) = self.tool_state.surfaces.get(sid).cloned() else {
                return self.unsupported_at(now, env, boundary);
            };
            original["control"] = expected.into();
            if original != changed {
                return self.unsupported_at(now, env, boundary);
            }
        }
        let out = self.authority.apply_with_witnesses(
            Input::FinishRoleSwitch {
                request_id: request_id.into(),
                surface_id: sid.into(),
                success,
            },
            vec![boundary],
        )?;
        if out.reason.is_some() {
            return Ok(());
        }
        if let Some(surface) = self.role_switch_surfaces.remove(sid) {
            if success {
                let event = serde_json::from_value(
                    serde_json::json!({"schema":"surface_event/v0.2","event":"state_changed","data":{"surface":surface}}),
                )?;
                self.tool_state
                    .retain(&Command::SurfaceEvent(Box::new(event)));
            }
        }
        // Update host authority before resolving its correlated success reply.
        if let Some(event) = self.tool_state.surface_event(sid, self.authority.state()) {
            self.fanout_at(now, event);
        }
        self.send_at(
            now,
            &pending.sender,
            Command::RoleSwitchResult(Box::new(result.clone())),
        )
    }
}
