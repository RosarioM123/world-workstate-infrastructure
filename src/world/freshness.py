"""Evidence freshness and re-verification triggers.

Evidence ages. A finding observed a month ago, past its declared
``valid_until``, or with no timestamp at all must not look identical
to a fresh one when a successor decides whether a claim still holds.
Freshness is derived from the evidence timestamps at read time, never
stored, so it cannot go stale itself.

Classification per evidence item:

- ``stale``: ``valid_until`` has passed, or the age exceeds the
  caller's ``max_age_seconds`` policy when one is given.
- ``unknown``: no ``observed_at`` and no ``valid_until``; age cannot
  be determined. Unknown is never reported as fresh.
- ``fresh``: otherwise.

A claim needs re-verification when every supporting evidence item is
stale, or when its support's age is unknown. The trigger names the
decisions resting on the claim, so the blast radius is visible
before anyone acts on the stale basis. This is a structural check on
timestamps the author declared; it does not verify the evidence was
true when observed.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from .handoff import AgentState, _parse_timestamp


def evidence_freshness(
    state: AgentState,
    *,
    now: datetime | None = None,
    max_age_seconds: float | None = None,
) -> list[dict[str, Any]]:
    """Classify each evidence item fresh, stale, or unknown."""
    if max_age_seconds is not None:
        if isinstance(max_age_seconds, bool) or not isinstance(
            max_age_seconds, (int, float)
        ):
            raise TypeError("max_age_seconds must be a number or None")
        if not math.isfinite(max_age_seconds) or max_age_seconds < 0:
            raise ValueError("max_age_seconds must be finite and nonnegative")
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        raise ValueError("now must carry a UTC offset")
    report: list[dict[str, Any]] = []
    for item in state.evidence:
        observed = _parse_timestamp(item.observed_at, "observed_at")
        valid_until = _parse_timestamp(item.valid_until, "valid_until")
        age = (moment - observed).total_seconds() if observed else None
        if (
            valid_until is not None
            and moment > valid_until
            or (
                max_age_seconds is not None
                and age is not None
                and age > max_age_seconds
            )
        ):
            status = "stale"
        elif observed is None and valid_until is None:
            status = "unknown"
        elif age is not None and age < 0:
            # Future-dated evidence: clock skew or a forged timestamp.
            # Its age cannot be trusted, so it is not fresh.
            status = "unknown"
        else:
            status = "fresh"
        report.append(
            {
                "evidence_id": item.id,
                "status": status,
                "age_seconds": age,
                "observed_at": item.observed_at,
                "valid_until": item.valid_until,
            }
        )
    return report


def reverification_triggers(
    state: AgentState,
    *,
    now: datetime | None = None,
    max_age_seconds: float | None = None,
) -> list[dict[str, Any]]:
    """Claims whose supporting evidence is stale or of unknown age.

    Each trigger carries the claim id, the reason, the evidence ids
    involved, and the decisions resting on the claim.
    """
    freshness = {
        r["evidence_id"]: r["status"]
        for r in evidence_freshness(state, now=now, max_age_seconds=max_age_seconds)
    }
    triggers: list[dict[str, Any]] = []
    for claim in state.claims:
        supporting = [eid for eid in claim.evidence_ids if eid in freshness]
        missing = [eid for eid in claim.evidence_ids if eid not in freshness]
        if missing:
            # A citation to evidence that does not exist is the
            # strongest re-verification signal there is; it used to
            # be silently skipped because supporting was empty.
            triggers.append(
                {
                    "claim_id": claim.id,
                    "reason": "supporting evidence missing",
                    "evidence_ids": supporting,
                    "missing_evidence_ids": missing,
                    "decision_ids": [
                        d.id for d in state.decisions if claim.id in d.claim_ids
                    ],
                }
            )
            continue
        if not supporting:
            continue
        statuses = {freshness[eid] for eid in supporting}
        if statuses == {"stale"}:
            reason = "all supporting evidence stale"
        elif "fresh" not in statuses and "unknown" in statuses:
            reason = "supporting evidence age unknown"
        else:
            continue
        triggers.append(
            {
                "claim_id": claim.id,
                "reason": reason,
                "evidence_ids": supporting,
                "decision_ids": [
                    d.id for d in state.decisions if claim.id in d.claim_ids
                ],
            }
        )
    return triggers
