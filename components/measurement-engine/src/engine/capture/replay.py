"""Project the native recorder disposition after custody verifies a sealed cut."""


def replay_status(counts, sealed_count):
    """Mirror ReplayCut after validating structure, drain and custody."""
    if counts["dropped"]:
        disposition = "OVERFLOW"
    elif counts["emitted"] == 0:
        disposition = "NO_SAMPLED_RECORDS"
    else:
        disposition = "COMPLETE"
    sampled = disposition == "COMPLETE"
    return {
        "disposition": disposition,
        "sampled_attribution": sampled,
        "exact_attribution": sampled and counts["unsampled"] == 0 and sealed_count == 0,
    }
