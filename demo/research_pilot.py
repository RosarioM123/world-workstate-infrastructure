"""Demo: the Prompt 6 investment research pilot, scripted roles.

Five steps through the shipped `World` path, on a fictional
company with illustrative figures (see
`experiments/research-pilot/PROTOCOL.md`): a collector starts
the project, an evaluator adds confirming evidence, a challenger
revises the unsupported thesis, a human approves the revision,
and new evidence arrives that invalidates an assumption and
flags what it affects. The roles are fixed scripts, not models:
the pilot measures workflow mechanics, not model skill and not
any investment conclusion.

Run:  python demo/research_pilot.py
Then: python demo/research_pilot_resume.py (fresh process, reads
only the world file). The demo world lives in `demo/demo-data/`
(gitignored); set WORLD_DEMO_DIR to relocate it. Results are
written to `experiments/research-pilot/results/run-2026-11-29.json`.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import demo_dir

from world import (
    HUMAN_REVIEWER_ACTOR,
    AgentState,
    Decision,
    Evidence,
    Task,
    World,
    affected_by_evidence,
    approve_decision,
    load_state,
    new_research_project,
    save_state,
    thesis_challenge_report,
)
from world.handoff import Assumption

PILOT_WORLD = "research-harborline"

RESULTS_PATH = Path(
    os.environ.get(
        "WORLD_PILOT_RESULTS",
        Path(__file__).resolve().parent.parent
        / "experiments"
        / "research-pilot"
        / "results"
        / "run-2026-11-29.json",
    )
)


def _impact_ids(impact: dict[str, list]) -> dict[str, list[str]]:
    return {
        "decisions": [d.id for d in impact["decisions"]],
        "assumptions": [a.id for a in impact["assumptions"]],
        "tasks": [t.id for t in impact["tasks"]],
    }


def main() -> int:
    data_dir = demo_dir()
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / f"{PILOT_WORLD}.db"
    if db_path.exists():
        db_path.unlink()
        print(f"reset: removed previous pilot world at {db_path}")

    work = World(PILOT_WORLD, dir=data_dir)
    print(f"Collector: opened world {PILOT_WORLD!r} at {work.path}")
    print("Company is fictional; every figure below is illustrative.")

    # 1. Collector starts the project.
    project = new_research_project(
        company="Harborline Renewables, Inc. (fictional)",
        objective="decide whether to initiate coverage with a buy-equivalent stance",
        research_questions=[
            "Is the order backlog real or concentrated in one customer?",
            "Can the battery line scale without new capital?",
        ],
        thesis="Initiate coverage with a buy-equivalent stance",
        thesis_rationale=("Illustrative backlog growth plus a funded scale-up plan."),
        bull_case="Backlog converts at the illustrative rate and margins expand.",
        bear_case="The largest customer delays and the line needs new capital.",
        valuation=(
            "Illustrative DCF value of $18 per share against a $14 price.",
            "valuation/dcf-v1.xlsx (local file, reference only)",
        ),
        tasks=[
            Task(
                title="Verify the backlog customer by customer",
                id="t-backlog",
                status="in_progress",
                owner="agent-collector",
                serves=["bull-case", "bear-case"],
            ),
            Task(
                title="Check the scale-up funding plan",
                id="t-funding",
                status="proposed",
                owner="agent-collector",
                serves=["thesis"],
            ),
            Task(
                title="Write the initiation note",
                id="t-note",
                status="proposed",
                owner="agent-evaluator",
                depends_on=["t-backlog", "t-funding"],
                serves=["thesis"],
            ),
        ],
    )
    project.evidence.append(
        Evidence(
            claim="Illustrative order book of $240mm, 60 percent from one customer.",
            source="filing/illustrative-10q.txt (reference only)",
            id="ev-backlog",
            kind="document",
        )
    )
    seq1 = save_state(
        work, project, actor="agent-collector", note="research project started"
    )
    print(
        f"committed seq {seq1}: project started (thesis proposed, bull/bear cases, valuation reference)"
    )

    # 2. Evaluator adds confirming evidence and validates an assumption.
    state = load_state(work)
    state.evidence.append(
        Evidence(
            claim="Illustrative filing: the largest customer confirmed its payment schedule.",
            source="filing/illustrative-10q.txt (reference only)",
            id="ev-confirm",
            kind="document",
        )
    )
    state.assumptions.append(
        Assumption(
            text="The largest customer pays on schedule.",
            id="a-schedule",
            confidence="high",
            status="validated",
            validated_by="ev-confirm",
        )
    )
    state.tasks[0].status = "done"
    seq2 = save_state(
        work,
        state,
        actor="agent-evaluator",
        note="backlog verified, schedule confirmed",
    )
    print(
        f"committed seq {seq2}: evaluator confirmed the schedule (a-schedule validated, t-backlog done)"
    )

    # 3. Challenger finds the thesis unsupported and revises it.
    state = load_state(work)
    report = thesis_challenge_report(state)
    flagged = [row["decision_id"] for row in report["unsupported_decisions"]]
    print(
        f"challenger report: unsupported decisions {flagged}, proposed {report['proposed_decisions']}"
    )
    revised = AgentState(
        objective=state.objective,
        decisions=[
            Decision(
                text=state.decisions[0].text,
                rationale=state.decisions[0].rationale,
                id="thesis",
                status="superseded",
            ),
            Decision(
                text="Initiate coverage with a buy-equivalent stance, backlog risk noted",
                rationale=(
                    "The schedule is confirmed, but the thesis cited no evidence; "
                    "the revision cites the confirmation and the valuation."
                ),
                id="d-thesis-v2",
                status="proposed",
                supersedes="thesis",
                evidence_ids=["ev-confirm", "valuation-1"],
            ),
        ],
        evidence=list(state.evidence),
        open_questions=list(state.open_questions),
        next_actions=["Price the initiation note against the revised thesis"],
        assumptions=list(state.assumptions),
        tasks=list(state.tasks),
    )
    seq3 = save_state(
        work, revised, actor="agent-challenger", note="d-thesis-v2 supersedes thesis"
    )
    print(
        f"committed seq {seq3}: challenger revised the thesis (d-thesis-v2 supersedes thesis)"
    )

    # 4. Human approval. The actor string is self-asserted: this
    #    records an approval convention, not a verified identity.
    state = load_state(work)
    approved = approve_decision(state, "d-thesis-v2")
    seq4 = save_state(
        work, approved, actor=HUMAN_REVIEWER_ACTOR, note="human approved thesis"
    )
    print(
        f"committed seq {seq4}: human approved d-thesis-v2 (actor {HUMAN_REVIEWER_ACTOR!r}, self-asserted)"
    )

    # 5. New evidence arrives: the largest customer delayed.
    state = load_state(work)
    state.evidence.append(
        Evidence(
            claim="Illustrative filing: the largest customer delayed its order.",
            source="filing/illustrative-10q.txt (reference only)",
            id="ev-delay",
            kind="document",
        )
    )
    for a in state.assumptions:
        if a.id == "a-schedule":
            a.status = "invalidated"
    state.decisions.append(
        Decision(
            text="Treat the backlog as at-risk until the delay clears.",
            rationale="The illustrative filing reports the delay.",
            id="d-delay",
            status="accepted",
            evidence_ids=["ev-delay"],
        )
    )
    state.tasks.append(
        Task(
            title="Re-run the backlog model on the delayed schedule",
            id="t-remodel",
            status="proposed",
            owner="agent-evaluator",
            serves=["d-delay"],
        )
    )
    state.tasks.append(
        Task(
            title="Draft the revised note section",
            id="t-redraft",
            status="proposed",
            owner="agent-evaluator",
            depends_on=["t-remodel"],
        )
    )
    seq5 = save_state(
        work, state, actor="agent-evaluator", note="new evidence ev-delay recorded"
    )
    print(
        f"committed seq {seq5}: new evidence ev-delay recorded (a-schedule invalidated)"
    )

    # Measure what the new evidence affects, and what it weakens.
    final = load_state(work)
    delay_impact = _impact_ids(affected_by_evidence(final, "ev-delay"))
    confirm_impact = _impact_ids(affected_by_evidence(final, "ev-confirm"))
    final_report = thesis_challenge_report(final)
    weakened = [
        (row["decision_id"], row["kind"])
        for row in final_report["unsupported_decisions"]
    ]
    print(f"ev-delay affects: {delay_impact}")
    print(f"ev-confirm affects: {confirm_impact}")
    print(f"challenge report on final state: weakened {weakened}")
    print(f"verify() inside the pilot: {work.verify()}")
    print("Pilot process exiting now. Only the world file survives.")

    results = {
        "world": PILOT_WORLD,
        "seqs": {
            "start": seq1,
            "evaluate": seq2,
            "challenge": seq3,
            "approve": seq4,
            "new_evidence": seq5,
        },
        "challenge_before_revision": {
            "unsupported_decisions": flagged,
            "proposed_decisions": report["proposed_decisions"],
        },
        "ev_delay_impact": delay_impact,
        "ev_confirm_impact": confirm_impact,
        "final_challenge_report": {
            "unsupported_decisions": [
                {"decision_id": row["decision_id"], "kind": row["kind"]}
                for row in final_report["unsupported_decisions"]
            ],
            "proposed_decisions": final_report["proposed_decisions"],
            "blocked_tasks": final_report["blocked_tasks"],
        },
        "verify": work.verify(),
        "figures": "illustrative; company fictional; no investment conclusion",
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n")
    print(f"results written to {RESULTS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
