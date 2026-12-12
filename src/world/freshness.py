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

A claim needs re-verification when it has no supporting evidence
(only contradicting or context items, or none at all), when every
supporting item is stale, or when its support's age is unknown.
Stance matters: a fresh contradiction does not refresh stale
support. Decisions citing stale evidence directly and assumptions
validated by stale evidence trigger too; a claim-only scan used to
miss both. Retracted and superseded claims are history and do not
trigger. The trigger names the decisions resting on the claim, so
the blast radius is visible before anyone acts on the stale basis.
This is a structural check on timestamps the author declared; it
does not verify the evidence was true when observed.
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
    """Live claims, decisions, and assumptions on stale or absent support.

    Each trigger carries ``subject_kind`` and ``subject_id``, the
    reason, and the evidence ids involved. Claim triggers also keep
    ``claim_id`` and ``decision_ids`` (the decisions resting on the
    claim). Only evidence with stance ``"supports"`` counts as
    support.
    """
    freshness = {
        r["evidence_id"]: r["status"]
        for r in evidence_freshness(state, now=now, max_age_seconds=max_age_seconds)
    }
    stance = {e.id: e.stance for e in state.evidence if e.id}
    triggers: list[dict[str, Any]] = []

    def assess(cited: list[str]) -> tuple[str, list[str], list[str]] | None:
        """(reason, supporting, missing) or None when support is fresh."""
        missing = [eid for eid in cited if eid not in freshness]
        supporting = [
            eid
            for eid in cited
            if eid in freshness and stance.get(eid) == "supports"
        ]
        if missing:
            # A citation to evidence that does not exist is the
            # strongest re-verification signal there is.
            return "supporting evidence missing", supporting, missing
        if not supporting:
            return "no supporting evidence", supporting, missing
        statuses = {freshness[eid] for eid in supporting}
        if statuses == {"stale"}:
            return "all supporting evidence stale", supporting, missing
        if "fresh" not in statuses and "unknown" in statuses:
            return "supporting evidence age unknown", supporting, missing
        return None

    for claim in state.claims:
        if claim.status in ("superseded", "retracted"):
            continue
        verdict = assess(list(claim.evidence_ids))
        if verdict is None:
            continue
        reason, supporting, missing = verdict
        trigger: dict[str, Any] = {
            "subject_kind": "claim",
            "subject_id": claim.id,
            "claim_id": claim.id,
            "reason": reason,
            "evidence_ids": supporting,
            "decision_ids": [
                d.id
                for d in state.decisions
                if claim.id in d.claim_ids
                and d.status in ("proposed", "accepted")
            ],
        }
        if missing:
            trigger["missing_evidence_ids"] = missing
        triggers.append(trigger)
    for decision in state.decisions:
        if decision.status not in ("proposed", "accepted"):
            continue
        if not decision.evidence_ids:
            continue  # claim-mediated support triggers via the claim
        verdict = assess(list(decision.evidence_ids))
        if verdict is None:
            continue
        reason, supporting, missing = verdict
        trigger = {
            "subject_kind": "decision",
            "subject_id": decision.id,
            "reason": reason,
            "evidence_ids": supporting,
            "decision_ids": [decision.id],
        }
        if missing:
            trigger["missing_evidence_ids"] = missing
        triggers.append(trigger)
    for assumption in state.assumptions:
        if assumption.status in ("invalidated",) or not assumption.validated_by:
            continue
        verdict = assess([assumption.validated_by])
        if verdict is None:
            continue
        reason, supporting, missing = verdict
        trigger = {
            "subject_kind": "assumption",
            "subject_id": assumption.id,
            "reason": reason,
            "evidence_ids": supporting,
            "decision_ids": [],
        }
        if missing:
            trigger["missing_evidence_ids"] = missing
        triggers.append(trigger)
    return triggers
