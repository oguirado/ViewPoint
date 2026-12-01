//! Grant binding and signature verification for the frozen FC admission slice.
//! The caller supplies the pinned Tools key and authoritative ledger evidence.
//! The offline fixture crate supplies the Ed25519 implementation for this slice.

use serde::de::{self, MapAccess, SeqAccess, Visitor};
use serde::{Deserialize, Deserializer};
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use std::fmt;

const SIGNING_DOMAIN: &[u8] = b"viewpoint.fc.v1\n";
const MAX_SAFE_INTEGER: u64 = (1 << 53) - 1;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Refusal {
    InvalidRequest,
    GrantRequired,
    GrantInvalid,
    GrantMismatch,
    GrantExpired,
    GrantUnavailable,
    StaleEpoch,
    LeaseConflict,
    RequestIdConflict,
    DomainLeaseRequired,
}

impl Refusal {
    pub const fn code(self) -> &'static str {
        match self {
            Self::InvalidRequest => "INVALID_REQUEST",
            Self::GrantRequired => "GRANT_REQUIRED",
            Self::GrantInvalid => "GRANT_INVALID",
            Self::GrantMismatch => "GRANT_MISMATCH",
            Self::GrantExpired => "GRANT_EXPIRED",
            Self::GrantUnavailable => "GRANT_UNAVAILABLE",
            Self::StaleEpoch => "STALE_EPOCH",
            Self::LeaseConflict => "LEASE_CONFLICT",
            Self::RequestIdConflict => "REQUEST_ID_CONFLICT",
            Self::DomainLeaseRequired => "DOMAIN_LEASE_REQUIRED",
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "snake_case")]
pub enum Backend {
    Firecracker,
    Docker,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq)]
#[serde(rename_all = "snake_case")]
enum Priority {
    OperatorInteractive,
    AgentForeground,
    Background,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Signer {
    iss: String,
    kid: String,
    alg: String,
    sig: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct ReceiptRef {
    id: String,
    sha256: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum PsiMode {
    Shadow,
    Enforce,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum PsiDecision {
    Pass,
    WouldRefuse,
    Unavailable,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PsiMetrics {
    memory_full_avg10_bps: u16,
    cpu_some_avg10_bps: u16,
    io_full_avg10_bps: u16,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Psi {
    mode: PsiMode,
    decision: PsiDecision,
    policy_sha256: String,
    sampled_mono_ns: Option<String>,
    metrics: Option<PsiMetrics>,
}

impl Psi {
    fn valid(&self, raw: &Value) -> bool {
        if !digest_text(&self.policy_sha256) {
            return false;
        }
        match (
            &self.mode,
            &self.decision,
            &self.sampled_mono_ns,
            &self.metrics,
        ) {
            (PsiMode::Shadow, PsiDecision::Unavailable, None, None) => {
                raw.get("sampled_mono_ns").is_none() && raw.get("metrics").is_none()
            }
            (_, PsiDecision::Pass, Some(sample), Some(metrics))
            | (PsiMode::Shadow, PsiDecision::WouldRefuse, Some(sample), Some(metrics)) => {
                decimal(sample).is_some()
                    && [
                        metrics.memory_full_avg10_bps,
                        metrics.cpu_some_avg10_bps,
                        metrics.io_full_avg10_bps,
                    ]
                    .into_iter()
                    .all(|metric| metric <= 10_000)
            }
            _ => false,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Grant {
    schema: String,
    host_id: String,
    boot_id: String,
    principal_id: String,
    slot_id: String,
    lease_id: String,
    epoch: u64,
    attempt_id: String,
    profile_sha256: String,
    backend: Backend,
    admission_request_id: String,
    ram_reservation_bytes: u64,
    issued_mono_ns: String,
    expires_mono_ns: String,
    receipt_ref: ReceiptRef,
    psi: Psi,
    signer: Signer,
    priority_class: Priority,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct VerifiedGrant {
    pub(super) host_id: String,
    pub(super) boot_id: String,
    pub(super) principal_id: String,
    pub(super) slot_id: String,
    pub(super) lease_id: String,
    pub(super) attempt_id: String,
    pub(super) epoch: u64,
    pub(super) issued_ns: u64,
    pub(super) expires_ns: u64,
}

#[derive(Clone, Copy)]
pub struct ExpectedBinding<'a> {
    pub host_id: &'a str,
    pub boot_id: &'a str,
    pub principal_id: &'a str,
    pub slot_id: &'a str,
    pub lease_id: &'a str,
    pub attempt_id: &'a str,
    pub epoch: u64,
    pub backend: Backend,
    pub admission_request_id: &'a str,
    pub requested_ram_bytes: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LedgerDecision {
    Admitted,
    Refused,
}

/// Immutable receipt bytes and an authenticated ledger lookup for the admission.
#[derive(Clone, Copy)]
pub struct AdmissionEvidence<'a> {
    pub receipt_id: &'a str,
    pub receipt_bytes: &'a [u8],
    pub request_id: &'a str,
    pub attempt_id: &'a str,
    pub decision: LedgerDecision,
}

/// A host pin for the Tools admission-grant role and its audience host.
pub struct ToolsPin<'a> {
    pub issuer: &'a str,
    pub key_id: &'a str,
    pub audience_host_id: &'a str,
    pub public_key: [u8; 32],
}

pub trait Ed25519Verifier {
    fn verify_ed25519(&self, key: &[u8; 32], message: &[u8], signature: &[u8; 64]) -> bool;
}

pub struct GrantVerifier<'a, V> {
    pub tools_pin: ToolsPin<'a>,
    pub crypto: V,
    pub max_grant_ttl_ns: u64,
}

impl<V: Ed25519Verifier> GrantVerifier<'_, V> {
    /// The caller supplies the complete schema-validated profile, the host's
    /// current monotonic time, and evidence retrieved from its admission ledger.
    pub fn verify(
        &self,
        raw: Option<&str>,
        profile_json: &str,
        binding: &ExpectedBinding<'_>,
        evidence: Option<&AdmissionEvidence<'_>>,
        now_ns: u64,
    ) -> Result<VerifiedGrant, Refusal> {
        let mut body =
            strict_json(raw.ok_or(Refusal::GrantRequired)?).map_err(|_| Refusal::GrantInvalid)?;
        let grant: Grant =
            serde_json::from_value(body.clone()).map_err(|_| Refusal::GrantInvalid)?;
        let signer = &grant.signer;
        let (issued, expires) = self.validate_shape(&grant, &body["psi"])?;
        let signature = decode_signature(&signer.sig).ok_or(Refusal::GrantInvalid)?;
        body.get_mut("signer")
            .and_then(Value::as_object_mut)
            .and_then(|signer| signer.remove("sig"))
            .ok_or(Refusal::GrantInvalid)?;
        let mut signed = SIGNING_DOMAIN.to_vec();
        write_jcs(&body, &mut signed).map_err(|_| Refusal::GrantInvalid)?;
        if signer.iss != self.tools_pin.issuer
            || signer.kid != self.tools_pin.key_id
            || binding.host_id != self.tools_pin.audience_host_id
            || !self
                .crypto
                .verify_ed25519(&self.tools_pin.public_key, &signed, &signature)
        {
            return Err(Refusal::GrantInvalid);
        }
        let evidence = evidence.ok_or(Refusal::GrantUnavailable)?;
        if evidence.decision != LedgerDecision::Admitted
            || evidence.receipt_id != grant.receipt_ref.id
            || evidence.request_id != grant.admission_request_id
            || evidence.attempt_id != grant.attempt_id
            || sha256_hex(evidence.receipt_bytes) != grant.receipt_ref.sha256
        {
            return Err(Refusal::GrantInvalid);
        }
        if grant.epoch != binding.epoch {
            return Err(Refusal::StaleEpoch);
        }
        let profile = strict_json(profile_json).map_err(|_| Refusal::InvalidRequest)?;
        let mut canonical = Vec::new();
        write_jcs(&profile, &mut canonical).map_err(|_| Refusal::InvalidRequest)?;
        check_binding(&grant, &profile, &canonical, binding)?;
        if !(issued..expires).contains(&now_ns) {
            return Err(Refusal::GrantExpired);
        }
        Ok(VerifiedGrant {
            host_id: grant.host_id,
            boot_id: grant.boot_id,
            principal_id: grant.principal_id,
            slot_id: grant.slot_id,
            lease_id: grant.lease_id,
            attempt_id: grant.attempt_id,
            epoch: grant.epoch,
            issued_ns: issued,
            expires_ns: expires,
        })
    }

    fn validate_shape(&self, grant: &Grant, psi: &Value) -> Result<(u64, u64), Refusal> {
        let issued = decimal(&grant.issued_mono_ns).ok_or(Refusal::GrantInvalid)?;
        let expires = decimal(&grant.expires_mono_ns).ok_or(Refusal::GrantInvalid)?;
        if grant.schema != "vp.admission_grant/v1"
            || grant.signer.alg != "Ed25519"
            || !is_boot_id(&grant.boot_id)
            || ![
                &grant.host_id,
                &grant.principal_id,
                &grant.slot_id,
                &grant.lease_id,
                &grant.attempt_id,
                &grant.admission_request_id,
                &grant.receipt_ref.id,
                &grant.signer.iss,
                &grant.signer.kid,
            ]
            .into_iter()
            .all(|id| identifier(id))
            || !digest_text(&grant.profile_sha256)
            || !digest_text(&grant.receipt_ref.sha256)
            || grant.epoch == 0
            || grant.ram_reservation_bytes == 0
            || !grant.psi.valid(psi)
            || expires <= issued
            || expires - issued > self.max_grant_ttl_ns
        {
            return Err(Refusal::GrantInvalid);
        }
        Ok((issued, expires))
    }
}

fn check_binding(
    grant: &Grant,
    profile: &Value,
    canonical: &[u8],
    expected: &ExpectedBinding<'_>,
) -> Result<(), Refusal> {
    let memory = profile["resources"]["memory_max_bytes"]
        .as_u64()
        .filter(|&bytes| bytes > 0)
        .ok_or(Refusal::InvalidRequest)?;
    let priority: Priority = serde_json::from_value(profile["priority_class"].clone())
        .map_err(|_| Refusal::InvalidRequest)?;
    let backend: Backend =
        serde_json::from_value(profile["backend"].clone()).map_err(|_| Refusal::GrantMismatch)?;
    if profile["schema"] != "vp.capsule_profile/v1"
        || grant.host_id != expected.host_id
        || grant.boot_id != expected.boot_id
        || grant.principal_id != expected.principal_id
        || grant.slot_id != expected.slot_id
        || grant.lease_id != expected.lease_id
        || grant.attempt_id != expected.attempt_id
        || grant.admission_request_id != expected.admission_request_id
        || grant.backend != expected.backend
        || grant.backend != backend
        || grant.profile_sha256 != sha256_hex(canonical)
        || grant.priority_class != priority
        || grant.ram_reservation_bytes < memory.max(expected.requested_ram_bytes)
    {
        return Err(Refusal::GrantMismatch);
    }
    Ok(())
}

fn identifier(text: &str) -> bool {
    (1..=160).contains(&text.len())
        && text.as_bytes()[0].is_ascii_alphanumeric()
        && text
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || b"_.:-".contains(&byte))
}

fn is_boot_id(text: &str) -> bool {
    text.len() == 36
        && text.bytes().enumerate().all(|(index, byte)| match index {
            8 | 13 | 18 | 23 => byte == b'-',
            _ => lower_hex(byte),
        })
}

fn lower_hex(byte: u8) -> bool {
    byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte)
}

fn digest_text(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(lower_hex)
}

fn decimal(text: &str) -> Option<u64> {
    if text.is_empty()
        || (text.len() > 1 && text.starts_with('0'))
        || !text.bytes().all(|byte| byte.is_ascii_digit())
    {
        return None;
    }
    text.parse().ok()
}

fn sha256_hex(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn decode_signature(text: &str) -> Option<[u8; 64]> {
    if text.len() != 86 {
        return None;
    }
    let mut signature = [0; 64];
    let mut bits = 0u8;
    let mut remainder = 0u16;
    let mut output = signature.iter_mut();
    for byte in text.bytes() {
        let value = match byte {
            b'A'..=b'Z' => byte - b'A',
            b'a'..=b'z' => byte - b'a' + 26,
            b'0'..=b'9' => byte - b'0' + 52,
            b'-' => 62,
            b'_' => 63,
            _ => return None,
        };
        remainder = (remainder << 6) | u16::from(value);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            *output.next()? = (remainder >> bits) as u8;
            remainder &= (1 << bits) - 1;
        }
    }
    (remainder == 0 && output.next().is_none()).then_some(signature)
}

fn strict_json(raw: &str) -> Result<Value, serde_json::Error> {
    serde_json::from_str::<UniqueValue>(raw).map(|unique| unique.0)
}

struct UniqueValue(Value);

impl<'de> Deserialize<'de> for UniqueValue {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        deserializer.deserialize_any(UniqueVisitor).map(Self)
    }
}

struct UniqueVisitor;

impl<'de> Visitor<'de> for UniqueVisitor {
    type Value = Value;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("unique-key JSON with safe integers")
    }

    fn visit_bool<E: de::Error>(self, value: bool) -> Result<Value, E> {
        Ok(Value::from(value))
    }

    fn visit_unit<E: de::Error>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }

    fn visit_str<E: de::Error>(self, value: &str) -> Result<Value, E> {
        Ok(Value::from(value))
    }

    fn visit_i64<E: de::Error>(self, value: i64) -> Result<Value, E> {
        if value.unsigned_abs() > MAX_SAFE_INTEGER {
            return Err(E::custom(
                "integer is outside the frozen schema's safe range",
            ));
        }
        Ok(Value::from(value))
    }

    fn visit_u64<E: de::Error>(self, value: u64) -> Result<Value, E> {
        if value > MAX_SAFE_INTEGER {
            return Err(E::custom(
                "integer is outside the frozen schema's safe range",
            ));
        }
        Ok(Value::from(value))
    }

    fn visit_f64<E: de::Error>(self, value: f64) -> Result<Value, E> {
        if value.fract() != 0.0 || value.abs() > MAX_SAFE_INTEGER as f64 {
            return Err(E::custom("the frozen schemas require safe integers"));
        }
        self.visit_i64(value as i64)
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut input: A) -> Result<Value, A::Error> {
        let mut values = Vec::new();
        while let Some(UniqueValue(value)) = input.next_element()? {
            values.push(value);
        }
        Ok(Value::Array(values))
    }

    fn visit_map<A: MapAccess<'de>>(self, mut input: A) -> Result<Value, A::Error> {
        let mut fields = Map::new();
        while let Some((key, UniqueValue(value))) = input.next_entry::<String, UniqueValue>()? {
            if fields.insert(key, value).is_some() {
                return Err(de::Error::custom("duplicate key"));
            }
        }
        Ok(Value::Object(fields))
    }
}

// RFC 8785 serialization for the frozen schemas' integer-only numeric domain.
fn write_jcs(value: &Value, out: &mut Vec<u8>) -> Result<(), serde_json::Error> {
    match value {
        Value::Object(map) => {
            let mut entries: Vec<_> = map.iter().collect();
            entries.sort_by(|(left, _), (right, _)| left.encode_utf16().cmp(right.encode_utf16()));
            out.push(b'{');
            for (index, (key, value)) in entries.into_iter().enumerate() {
                if index > 0 {
                    out.push(b',');
                }
                serde_json::to_writer(&mut *out, key)?;
                out.push(b':');
                write_jcs(value, out)?;
            }
            out.push(b'}');
        }
        Value::Array(items) => {
            out.push(b'[');
            for (index, item) in items.iter().enumerate() {
                if index > 0 {
                    out.push(b',');
                }
                write_jcs(item, out)?;
            }
            out.push(b']');
        }
        scalar => serde_json::to_writer(out, scalar)?,
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn jcs_sorts_by_utf16_and_preserves_json_escapes() {
        let value = strict_json(r#"{"\ue000":2,"\ud800\udc00":1,"a":"\b\n\u000f"}"#).unwrap();
        let mut output = Vec::new();
        write_jcs(&value, &mut output).unwrap();
        assert_eq!(
            String::from_utf8(output).unwrap(),
            "{\"a\":\"\\b\\n\\u000f\",\"𐀀\":1,\"\u{e000}\":2}"
        );
        assert!(strict_json("{\"fraction\":0.1}").is_err());
    }
}
