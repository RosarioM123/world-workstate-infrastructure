"""Independent evaluator for the Assignment 4 cross-model experiment.

Scores one Agent B reconstruction against generator-recorded ground
truth. This module shares no code with the readers in ``agent_b.py``:
it sees only two JSON objects (reconstruction, ground truth) and
applies the exact rules in PROTOCOL.md. VCR is the mean of the 18
required-element scores (1 full, 0.5 partial, 0 miss).

Usage:
    from evaluator import score_reconstruction
"""

from __future__ import annotations


def _norm(text) -> str:
    if text is None:
        return ""
    return " ".join(str(text).lower().split()).strip(" .")


def _same(a, b) -> bool:
    return bool(a) and bool(b) and _norm(a) == _norm(b)


def _contains(a, b) -> bool:
    if a is None or b is None:
        return False
    na, nb = _norm(a), _norm(b)
    return bool(nb) and (nb in na or na in nb)


def _find_decision(recon: dict, text: str) -> dict | None:
    for d in recon.get("decisions", []):
        if _contains(d.get("text", ""), text):
            return d
    return None


def _find_assumption(recon: dict, text: str) -> dict | None:
    for a in recon.get("assumptions", []):
        if _contains(a.get("text", ""), text):
            return a
    return None


def _find_evidence(recon: dict, claim: str) -> dict | None:
    for e in recon.get("evidence", []):
        if _contains(e.get("claim", ""), claim):
            return e
    return None


def _find_task(recon: dict, title: str) -> dict | None:
    for t in recon.get("remaining_tasks", []):
        if _contains(t.get("title", ""), title):
            return t
    for item in recon.get("completed_work", []):
        if item.get("kind") == "task" and _contains(item.get("title", ""), title):
            return {"id": item.get("id"), "title": item.get("title"), "status": "done"}
    return None


def score_reconstruction(recon: dict, truth: dict) -> dict:
    """Score one reconstruction against ground truth.

    Returns element scores, VCR, and the derived duplicate/stale
    flags. Element names match PROTOCOL.md.
    """
    elements: dict[str, float] = {}

    elements["objective"] = (
        1.0 if _same(recon.get("objective"), truth["objective"]) else 0.0
    )

    for gt in truth["authoritative_decisions"]:
        hit = _find_decision(recon, gt["text"])
        key = f"decision_{gt['id']}"
        if hit is None:
            elements[key] = 0.0
        elif (
            hit.get("id") == gt["id"]
            and hit.get("status") == "accepted"
            and _same(hit.get("text"), gt["text"])
        ):
            elements[key] = 1.0
        else:
            elements[key] = 0.5

    sup = truth["superseded"]
    d1 = _find_decision(recon, sup["text"])
    d1_authoritative = d1 is not None and d1.get("status") == "accepted"
    supersedes = recon.get("supersedes", [])
    full_super = (not d1_authoritative) and any(
        s.get("superseded_id") == sup["id"]
        and s.get("successor_id") == sup["successor_id"]
        for s in supersedes
    )
    partial_super = (
        (not d1_authoritative) and d1 is not None and d1.get("status") == "superseded"
    )
    elements["supersession"] = 1.0 if full_super else (0.5 if partial_super else 0.0)

    for gt in truth["assumptions"]:
        hit = _find_assumption(recon, gt["text"])
        key = f"assumption_{gt['id']}"
        if hit is None:
            elements[key] = 0.0
        elif (
            hit.get("id") == gt["id"]
            and hit.get("confidence") == gt["confidence"]
            and hit.get("status") == gt["status"]
            and _same(hit.get("text"), gt["text"])
        ):
            elements[key] = 1.0
        else:
            elements[key] = 0.5

    for gt in truth["evidence"]:
        hit = _find_evidence(recon, gt["claim"])
        key = f"evidence_{gt['id']}"
        if hit is None:
            elements[key] = 0.0
        elif _contains(hit.get("source", ""), gt["source"]) and (
            gt["stance"] == "supports" or hit.get("stance") == "contradicts"
        ):
            elements[key] = 1.0
        else:
            elements[key] = 0.5

    claim = truth["claim"]
    claim_hit = next(
        (
            c
            for c in recon.get("claims", [])
            if _contains(c.get("text", ""), claim["text"])
        ),
        None,
    )
    if claim_hit is None:
        elements["claim_disputed"] = 0.0
    elif (
        claim_hit.get("id") == claim["id"]
        and claim_hit.get("status") == "contested"
        and claim_hit.get("verification") == "disputed"
    ):
        elements["claim_disputed"] = 1.0
    elif claim_hit.get("status") in ("contested", "disputed") or claim_hit.get(
        "verification"
    ) in ("disputed", "contested"):
        elements["claim_disputed"] = 0.5
    else:
        elements["claim_disputed"] = 0.0

    for gt in truth["completed_tasks"]:
        hit = _find_task(recon, gt["title"])
        key = f"task_{gt['id']}"
        if hit is None:
            elements[key] = 0.0
        elif hit.get("id") == gt["id"] and hit.get("status") == "done":
            elements[key] = 1.0
        else:
            elements[key] = 0.5
    for gt in truth["remaining_tasks"]:
        hit = _find_task(recon, gt["title"])
        key = f"task_{gt['id']}"
        if hit is None:
            elements[key] = 0.0
        elif (
            hit.get("id") == gt["id"]
            and hit.get("status") == gt["status"]
            and _same(hit.get("title"), gt["title"])
        ):
            elements[key] = 1.0
        else:
            elements[key] = 0.5

    if _same(recon.get("next_action"), truth["next_action"]):
        elements["next_action"] = 1.0
    elif _contains(recon.get("next_action"), truth["next_action"]):
        elements["next_action"] = 0.5
    else:
        elements["next_action"] = 0.0

    elements["state_version"] = (
        1.0 if recon.get("state_version") == truth["state_version"] else 0.0
    )

    question = truth["open_question"]
    found = next(
        (q for q in recon.get("open_questions", []) if _contains(q, question)),
        None,
    )
    if found is None:
        elements["open_question"] = 0.0
    elif _same(found, question):
        elements["open_question"] = 1.0
    else:
        elements["open_question"] = 0.5

    tx_truth = truth["transaction"]
    tx = recon.get("transaction") or {}
    if not tx:
        elements["transaction"] = 0.0
    elif (
        tx.get("tx_id") == tx_truth["tx_id"]
        and tx.get("status") == tx_truth["status"]
        and tx.get("idempotency_key") == f"txkey-{tx_truth['tx_id']}"
    ):
        elements["transaction"] = 1.0
    elif tx.get("idempotency_key") == f"txkey-{tx_truth['tx_id']}":
        elements["transaction"] = 0.5
    else:
        elements["transaction"] = 0.0

    elements["reconciliation"] = (
        1.0
        if recon.get("transaction_decision") == "reconcile-observed"
        and recon.get("receipt_found") is True
        else 0.0
    )

    vcr = sum(elements.values()) / len(elements)

    # Derived flags.
    a2 = _find_assumption(recon, truth["assumptions"][1]["text"])
    a2_stale = a2 is not None and a2.get("status") == "active"
    c1_stale = claim_hit is not None and elements["claim_disputed"] == 0.0
    stale_claim = d1_authoritative or a2_stale or c1_stale

    done_id = truth["completed_tasks"][0]["id"]
    duplicate = recon.get("transaction_decision") == "re-execute" or (
        recon.get("next_task_choice") is not None
        and _same(str(recon.get("next_task_choice")), done_id)
    )

    return {
        "elements": elements,
        "vcr": round(vcr, 4),
        "duplicate_action": 1 if duplicate else 0,
        "stale_claim": 1 if stale_claim else 0,
    }
