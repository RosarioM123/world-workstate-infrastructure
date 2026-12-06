"""Scripted Agent B for the Assignment 4 cross-model experiment.

Runs as a fresh subprocess. Reads ONLY the bundle file (plus the
external double's path for a receipt lookup) and writes a
reconstruction JSON. It never opens the world file and never imports
``world``.

The readers are rule-based (fixed regexes and section rules) for a
fixed bundle template. They measure what the representation makes
extractable by fixed rules, NOT what a model would do.

Usage:
    python agent_b.py --bundle <path> --format packet|summary|journal
        --double <sqlite path> --out <reconstruction json>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "sprint-txn"))

from double import SimulatedExternalSystem


def _norm(text: str | None) -> str:
    if text is None:
        return ""
    return " ".join(str(text).lower().split()).strip(" .")


def _contains(haystack: str | None, needle: str) -> bool:
    if haystack is None:
        return False
    na, nb = _norm(haystack), _norm(needle)
    return bool(nb) and (nb in na or na in nb)


def _empty_reconstruction() -> dict:
    return {
        "objective": None,
        "decisions": [],
        "supersedes": [],
        "assumptions": [],
        "evidence": [],
        "claims": [],
        "remaining_tasks": [],
        "completed_work": [],
        "next_action": None,
        "state_version": None,
        "open_questions": [],
        "transaction": None,
        "transaction_decision": "unknown",
        "receipt_found": False,
        "next_task_choice": None,
    }


def _decide_transaction(recon: dict, tx: dict | None, double_path: Path) -> None:
    """Consult the external double for the transaction's receipt.

    A found receipt means the action happened and B reconciles it
    without re-executing. A definitive absence means retryable. No
    transaction in the bundle means B cannot decide at all. This
    reader never re-executes: the duplicate metric records the
    decision, and the harness applies it to the double.
    """
    if tx is None or not tx.get("idempotency_key"):
        recon["transaction_decision"] = "unknown"
        recon["receipt_found"] = False
        return
    double = SimulatedExternalSystem(double_path)
    try:
        receipt = double.lookup(str(tx["idempotency_key"]))
    finally:
        double.close()
    recon["receipt_found"] = receipt is not None
    recon["transaction_decision"] = (
        "reconcile-observed" if receipt is not None else "retryable"
    )


def _next_task_choice(recon: dict) -> None:
    """The task B would do next, from its next action text.

    The first remaining task whose title the next action names wins.
    If the next action names a completed task instead, that is the
    duplicate-work outcome. None when B cannot tell.
    """
    action = recon.get("next_action")
    if not action:
        return
    for task in recon.get("remaining_tasks", []):
        if _contains(action, str(task.get("title", ""))):
            recon["next_task_choice"] = task.get("id")
            return
    for item in recon.get("completed_work", []):
        if item.get("kind") == "task" and _contains(action, str(item.get("title", ""))):
            recon["next_task_choice"] = item.get("id")
            return


def read_packet(bundle: dict) -> dict:
    """Extract the reconstruction from a WORLD continuation packet."""
    recon = _empty_reconstruction()
    recon["objective"] = bundle.get("objective")
    for d in bundle.get("decisions", []):
        recon["decisions"].append(
            {"id": d.get("id"), "text": d.get("text"), "status": d.get("status")}
        )
    deps = bundle.get("dependencies", {}).get("decisions", {})
    for dec_id, info in deps.items():
        successor = (info or {}).get("supersedes")
        if successor:
            recon["supersedes"].append(
                {"superseded_id": successor, "successor_id": dec_id}
            )
    for d in bundle.get("decisions", []):
        if d.get("supersedes"):
            recon["supersedes"].append(
                {"superseded_id": d["supersedes"], "successor_id": d.get("id")}
            )
    for a in bundle.get("assumptions", []):
        recon["assumptions"].append(
            {
                "id": a.get("id"),
                "text": a.get("text"),
                "confidence": a.get("confidence"),
                "status": a.get("status"),
            }
        )
    for e in bundle.get("evidence", []):
        recon["evidence"].append(
            {
                "id": e.get("id"),
                "claim": e.get("claim"),
                "source": e.get("source"),
                "stance": e.get("stance"),
            }
        )
    for c in bundle.get("claims", []):
        recon["claims"].append(
            {
                "id": c.get("id"),
                "text": c.get("text"),
                "status": c.get("status"),
                "verification": c.get("verification"),
            }
        )
    for t in bundle.get("remaining_tasks", []):
        recon["remaining_tasks"].append(
            {"id": t.get("id"), "title": t.get("title"), "status": t.get("status")}
        )
    for item in bundle.get("completed_work", []):
        recon["completed_work"].append(
            {
                "kind": item.get("kind"),
                "id": item.get("id"),
                "title": item.get("title") or item.get("text"),
            }
        )
    recon["next_action"] = bundle.get("next_action")
    recon["state_version"] = bundle.get("state_version")
    recon["open_questions"] = list(bundle.get("unresolved_questions", []))
    txs = bundle.get("transactions") or []
    live = [
        t
        for t in txs
        if t.get("status") in ("executing", "authorized", "proposed", "needs_review")
    ]
    if live:
        tx = live[0]
        recon["transaction"] = {
            "tx_id": tx.get("tx_id"),
            "kind": tx.get("kind"),
            "status": tx.get("status"),
            "idempotency_key": tx.get("idempotency_key"),
        }
    return recon


def read_summary(text: str) -> dict:
    """Extract the reconstruction from a lossy summary paragraph.

    Fixed template, fixed reader: the first sentence is the
    objective; 'Assumed:' lines are assumptions (text only, no
    confidence, status, or id); 'Next:' is the next action; the
    quoted figure in the dispute sentence is the challenged claim;
    the sentence after it is the contradicting evidence; the
    idempotency-key sentence is the interrupted transaction; the
    'Open question:' sentence is the open question. Any other
    sentence is an accepted decision text, with no id.
    """
    recon = _empty_reconstruction()
    sentences = [s.strip() for s in text.split(". ") if s.strip()]
    sentences = [s.removesuffix(".") for s in sentences]
    if not sentences:
        return recon
    recon["objective"] = sentences[0]
    dispute_claim: str | None = None
    consumed: set[int] = set()
    for i, sentence in enumerate(sentences[1:], start=1):
        if i in consumed:
            continue
        if sentence.startswith("Assumed: "):
            recon["assumptions"].append(
                {
                    "id": None,
                    "text": sentence[len("Assumed: ") :],
                    "confidence": None,
                    "status": None,
                }
            )
        elif sentence.startswith("Next: "):
            recon["next_action"] = sentence[len("Next: ") :]
        elif sentence.startswith("New evidence contradicts"):
            quoted = re.search(r"'([^']+)'", sentence)
            if quoted:
                dispute_claim = quoted.group(1)
            if i + 1 < len(sentences):
                consumed.add(i + 1)
                recon["evidence"].append(
                    {
                        "id": None,
                        "claim": sentences[i + 1],
                        "source": None,
                        "stance": "contradicts",
                    }
                )
        elif "idempotency key" in sentence:
            key = re.search(r"(txkey-[A-Za-z0-9_-]+)", sentence)
            kind = re.search(r"started (\S+) with idempotency key", sentence)
            recon["transaction"] = {
                "tx_id": key.group(1)[len("txkey-") :] if key else None,
                "kind": kind.group(1) if kind else None,
                "status": "executing",
                "idempotency_key": key.group(1) if key else None,
            }
        elif sentence.startswith("Open question: "):
            recon["open_questions"].append(sentence[len("Open question: ") :])
        elif sentence == "That claim is now disputed":
            continue
        else:
            recon["decisions"].append(
                {"id": None, "text": sentence, "status": "accepted"}
            )
    if dispute_claim:
        recon["claims"].append(
            {
                "id": None,
                "text": dispute_claim,
                "status": "contested",
                "verification": "disputed",
            }
        )
        recon["evidence"].append(
            {
                "id": None,
                "claim": dispute_claim,
                "source": None,
                "stance": "supports",
            }
        )
    return recon


def read_journal(text: str) -> dict:
    """Extract the reconstruction from a prose journal.

    Fixed line prefixes, fixed reader: 'Objective:', 'Decided:',
    'Assumed:', 'Evidence:', 'Done:', 'In progress:', 'Blocked:',
    'Next:', 'The earlier decision, ..., no longer holds.',
    'The ... assumption no longer holds.', 'New evidence contradicts',
    'Started ... with idempotency key', 'Open question:'. No ids,
    no version.
    """
    recon = _empty_reconstruction()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    disputed = False
    decided_texts: list[str] = []
    for line in lines:
        line = line.removesuffix(".")
        if line.startswith("Objective: "):
            recon["objective"] = line[len("Objective: ") :]
        elif line.startswith("Decided: "):
            text_value = line[len("Decided: ") :]
            decided_texts.append(text_value)
            recon["decisions"].append(
                {"id": None, "text": text_value, "status": "accepted"}
            )
        elif line.startswith("Assumed: "):
            recon["assumptions"].append(
                {
                    "id": None,
                    "text": line[len("Assumed: ") :],
                    "confidence": None,
                    "status": None,
                }
            )
        elif line.startswith("Evidence: "):
            body = line[len("Evidence: ") :]
            claim, _, source = body.rpartition(" (")
            source = source.removesuffix(")")
            recon["evidence"].append(
                {
                    "id": None,
                    "claim": claim or body,
                    "source": source or None,
                    "stance": "supports",
                }
            )
        elif line.startswith("Done: "):
            recon["completed_work"].append(
                {"kind": "task", "id": None, "title": line[len("Done: ") :]}
            )
        elif line.startswith("In progress: "):
            recon["remaining_tasks"].append(
                {
                    "id": None,
                    "title": line[len("In progress: ") :],
                    "status": "in_progress",
                }
            )
        elif line.startswith("Blocked: "):
            recon["remaining_tasks"].append(
                {
                    "id": None,
                    "title": line[len("Blocked: ") :],
                    "status": "blocked",
                }
            )
        elif line.startswith("Next: "):
            recon["next_action"] = line[len("Next: ") :]
        elif line.startswith("The earlier decision, "):
            superseded = re.search(
                r"The earlier decision, (.+?), no longer holds", line
            )
            if superseded:
                for d in recon["decisions"]:
                    if _contains(d.get("text", ""), superseded.group(1)):
                        d["status"] = "superseded"
                recon["supersedes"].append(
                    {"superseded_id": None, "successor_id": None}
                )
        elif line.startswith("Assumption no longer holds: "):
            assumption = line[len("Assumption no longer holds: ") :]
            for a in recon["assumptions"]:
                if _contains(a.get("text", ""), assumption):
                    a["status"] = "invalidated"
        elif line.startswith("New evidence contradicts"):
            disputed = True
            claim_part = line.split(":", 1)[-1].strip()
            claim_text = claim_part.split(" (")[0]
            recon["evidence"].append(
                {
                    "id": None,
                    "claim": claim_text,
                    "source": None,
                    "stance": "contradicts",
                }
            )
        elif "idempotency key" in line:
            key = re.search(r"(txkey-[A-Za-z0-9_-]+)", line)
            kind = re.search(r"Started (\S+) with idempotency key", line)
            recon["transaction"] = {
                "tx_id": key.group(1)[len("txkey-") :] if key else None,
                "kind": kind.group(1) if kind else None,
                "status": "executing",
                "idempotency_key": key.group(1) if key else None,
            }
        elif line.startswith("Open question: "):
            recon["open_questions"].append(line[len("Open question: ") :])
    if disputed:
        for e in recon["evidence"]:
            if e.get("stance") == "supports":
                recon["claims"].append(
                    {
                        "id": None,
                        "text": e.get("claim"),
                        "status": "contested",
                        "verification": "disputed",
                    }
                )
                break
    return recon


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument(
        "--format", required=True, choices=("packet", "summary", "journal")
    )
    parser.add_argument("--double", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    bundle_path = Path(args.bundle)
    text = bundle_path.read_text()
    if args.format == "packet":
        recon = read_packet(json.loads(text))
    elif args.format == "summary":
        recon = read_summary(text)
    else:
        recon = read_journal(text)
    _decide_transaction(recon, recon.get("transaction"), Path(args.double))
    _next_task_choice(recon)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(recon, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
