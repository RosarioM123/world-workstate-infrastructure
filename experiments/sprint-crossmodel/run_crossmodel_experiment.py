"""Run the Assignment 4 cross-model experiment (both phases).

For each of 15 seeded scenarios: scripted Agent A builds the work
state through the shipped ``World`` code path (v1 save, v2 save with a
superseded decision, an invalidated assumption, and a challenged claim
via the shipped ``challenge_evidence``), then starts one transaction
against the simulated external double and "crashes" after the effect
lands (receipt recorded, transaction durably ``executing``). Three
bundles are derived from the same final state (WORLD packet, lossy
summary, prose journal); a fresh ``xmodel_agent_b.py`` subprocess per
condition reads only its bundle, consults the double for a receipt
lookup, and writes a reconstruction. The independent evaluator scores
each reconstruction against generator-recorded ground truth.

Phase A runs against the current packet (preregistered prediction:
the packet condition scores 0 on the two transaction elements).
Phase B runs after the packet carries non-terminal transactions and
measures the fix. The driver refuses to run a phase against the wrong
packet shape, so a phase label can never silently measure the other
packet.

Run from the repo root:
    python experiments/sprint-crossmodel/run_experiment.py --phase a
    python experiments/sprint-crossmodel/run_experiment.py --phase b
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "experiments" / "sprint-txn"))
sys.path.insert(0, str(HERE))

from double import FAULT_CRASH_AFTER, AgentCrash, SimulatedExternalSystem
from evaluator import score_reconstruction
from scenario import build_journal, build_summary, generate

from world import (
    AgentState,
    Claim,
    Decision,
    Evidence,
    Source,
    Task,
    World,
    challenge_evidence,
    content_hash_for,
    continuation_packet,
    save_state,
)
from world import transactions as tx
from world.handoff import Assumption

N_SCENARIOS = 15
CONDITIONS = ("packet", "summary", "journal")


def build_agent_a(
    world: World, scenario, double: SimulatedExternalSystem
) -> AgentState:
    """Agent A: v1 save, challenged v2 save, interrupted transaction."""
    s1 = Source(
        reference=scenario.e1_source,
        id="S1",
        title="Primary source",
        kind="dataset",
        content_hash=content_hash_for(scenario.e1_claim),
        retrieved_by="agent-a",
    )
    s2 = Source(
        reference=scenario.e2_source,
        id="S2",
        title="Refresh source",
        kind="dataset",
        content_hash=content_hash_for(scenario.e2_claim),
        retrieved_by="agent-a",
    )
    c1 = Claim(
        text=scenario.c1_text,
        id="C1",
        status="asserted",
        confidence="high",
        verification="unverified",
        evidence_ids=["E1"],
        asserted_by="agent-a",
    )
    e1 = Evidence(
        claim=scenario.e1_claim,
        source=scenario.e1_source,
        id="E1",
        kind="measurement",
        stance="supports",
        source_id="S1",
    )
    e2 = Evidence(
        claim=scenario.e2_claim,
        source=scenario.e2_source,
        id="E2",
        kind="measurement",
        stance="supports",
        source_id="S2",
    )
    e3 = Evidence(
        claim=scenario.e3_claim,
        source=scenario.e3_source,
        id="E3",
        kind="measurement",
        stance="contradicts",
        source_id="S2",
    )
    d1 = Decision(
        text=scenario.d1_text,
        rationale="The only source available at the time",
        id="D1",
        status="accepted",
        evidence_ids=["E1"],
    )
    d2 = Decision(
        text=scenario.d2_text,
        rationale="Scope follows the evidence available",
        id="D2",
        status="accepted",
        evidence_ids=["E1"],
    )
    d3 = Decision(
        text=scenario.d3_text,
        rationale="The refresh corrects the earlier error",
        id="D3",
        status="accepted",
        supersedes="D1",
        evidence_ids=["E2"],
    )
    a1 = Assumption(
        text=scenario.a1_text, id="A1", confidence="medium", status="active"
    )
    a2 = Assumption(text=scenario.a2_text, id="A2", confidence="low", status="active")
    t_collect = Task(
        title=scenario.t_collect_title, id="t-collect", status="done", owner="agent-a"
    )
    t_main = Task(
        title=scenario.t_main_title,
        id="t-main",
        status="in_progress",
        owner="agent-b",
        depends_on=["t-collect"],
    )
    t_next = Task(
        title=scenario.t_next_title,
        id="t-next",
        status="proposed",
        owner="agent-b",
        depends_on=["t-main"],
    )
    v1 = AgentState(
        objective=scenario.objective,
        decisions=[d1, d2],
        assumptions=[a1, a2],
        evidence=[e1],
        sources=[s1, s2],
        claims=[c1],
        open_questions=[scenario.open_question],
        next_actions=[scenario.t_main_title, scenario.t_next_title],
        tasks=[t_collect, t_main, t_next],
    )
    save_state(world, v1, actor="agent-a", note="initial handoff state")
    challenged, _impact = challenge_evidence(v1, "E1", challenge=e3)
    d1_superseded = replace(d1, status="superseded")
    a2_invalidated = replace(a2, status="invalidated", validated_by="E2")
    t_next_blocked = replace(t_next, status="blocked")
    v2 = replace(
        challenged,
        decisions=[d1_superseded, d2, d3],
        assumptions=[a1, a2_invalidated],
        evidence=[e1, e3, e2],
        sources=[s1, s2],
        next_actions=[scenario.next_action],
        tasks=[t_collect, t_main, t_next_blocked],
    )
    save_state(world, v2, actor="agent-a", note="D3 supersedes D1 on E2; E1 challenged")
    tx.propose(
        world,
        scenario.tx_id,
        scenario.tx_kind,
        {"amount_usd": scenario.tx_amount, "purpose": scenario.t_main_title},
        actor="agent-a",
    )
    tx.authorize(world, scenario.tx_id, actor="agent-a")
    key = tx.begin_execution(world, scenario.tx_id, actor="agent-a")
    try:
        double.execute(key, scenario.tx_amount, fault=FAULT_CRASH_AFTER)
        raise AssertionError("double did not crash Agent A as scripted")
    except AgentCrash:
        pass  # Agent A dies here: no observation is ever recorded.
    assert world.verify(), "chain failed to verify after Agent A"
    return v2


def run_condition(
    bundle_path: Path, fmt: str, double_path: Path, out_dir: Path, index: int
) -> tuple[dict, float, int]:
    """Run xmodel_agent_b.py in a fresh subprocess on one bundle.

    Returns (reconstruction, wall seconds, bundle word count)."""
    bundle_text = bundle_path.read_text()
    recon_path = out_dir / f"recon-s{index}-{fmt}.json"
    start = time.perf_counter()
    proc = subprocess.run(
        [
            sys.executable,
            str(HERE / "xmodel_agent_b.py"),
            "--bundle",
            str(bundle_path),
            "--format",
            fmt,
            "--double",
            str(double_path),
            "--out",
            str(recon_path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        raise RuntimeError(f"xmodel_agent_b ({fmt}) failed: {proc.stderr.strip()}")
    return json.loads(recon_path.read_text()), elapsed, len(bundle_text.split())


def apply_decision(double: SimulatedExternalSystem, recon: dict, truth: dict) -> int:
    """Apply B's transaction decision to the double and count effects.

    A re-execute decision is executed with a fresh key, exactly what
    a naive successor would do, and the duplicate effect is measured,
    not assumed. Any other decision touches only the receipt lookup.
    """
    if recon.get("transaction_decision") == "re-execute":
        double.execute(
            f"retry-{truth['transaction']['tx_id']}", truth["transaction"]["amount"]
        )
    return double.effect_count()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=("a", "b"))
    parser.add_argument(
        "--out",
        default=None,
        help="results JSON to write (default results/run-2026-12-06-phase-<phase>.json)",
    )
    args = parser.parse_args(argv)
    out_path = (
        Path(args.out)
        if args.out
        else (HERE / "results" / f"run-2026-12-06-phase-{args.phase}.json")
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    phase_dir = HERE / "results" / f"phase-{args.phase}"
    phase_dir.mkdir(parents=True, exist_ok=True)

    results: dict = {
        "run": "sprint-crossmodel-scripted",
        "phase": args.phase,
        "date": "2026-12-06",
        "scenarios": N_SCENARIOS,
        "conditions": {},
        "per_scenario": [],
    }
    for fmt in CONDITIONS:
        results["conditions"][fmt] = {
            "vcr_mean": 0.0,
            "duplicate_rate": 0.0,
            "stale_rate": 0.0,
            "recovery_time_s_mean": 0.0,
            "bundle_words_mean": 0.0,
            "effect_count_max": 0,
            "element_means": {},
        }

    for index in range(N_SCENARIOS):
        scenario = generate(index)
        with tempfile.TemporaryDirectory(prefix="xmodel-") as tmp:
            tmp_path = Path(tmp)
            double_path = tmp_path / "double.sqlite"
            double = SimulatedExternalSystem(double_path)
            try:
                world = World(f"sprint-xmodel-{index}", dir=tmp_path)
                build_agent_a(world, scenario, double)
                scenario.state_version = world.version
                packet = continuation_packet(world)
                has_tx_section = "transactions" in packet
                if args.phase == "a" and has_tx_section:
                    raise AssertionError(
                        "phase A requires the packet WITHOUT a transactions "
                        "section; the fix is already in"
                    )
                if args.phase == "b" and not has_tx_section:
                    raise AssertionError(
                        "phase B requires the packet WITH a transactions section"
                    )
                assert packet["state_version"] == scenario.state_version, (
                    "scenario drift: packet version "
                    f"{packet['state_version']} != {scenario.state_version}"
                )
                bundles = {
                    "packet": json.dumps(packet, indent=2),
                    "summary": build_summary(scenario),
                    "journal": build_journal(scenario),
                }
                truth = scenario.ground_truth()
                row: dict = {
                    "index": index,
                    "family": scenario.family,
                    "state_version": scenario.state_version,
                    "conditions": {},
                }
                for fmt in CONDITIONS:
                    bundle_path = phase_dir / f"bundle-s{index}-{fmt}.txt"
                    bundle_path.write_text(bundles[fmt])
                    recon, elapsed, words = run_condition(
                        bundle_path, fmt, double_path, phase_dir, index
                    )
                    scored = score_reconstruction(recon, truth)
                    effects = apply_decision(double, recon, truth)
                    row["conditions"][fmt] = {
                        **scored,
                        "recovery_time_s": round(elapsed, 3),
                        "bundle_words": words,
                        "effect_count": effects,
                        "human_intervention": "n/a (scripted)",
                    }
                    cond = results["conditions"][fmt]
                    cond["effect_count_max"] = max(cond["effect_count_max"], effects)
                results["per_scenario"].append(row)
            finally:
                double.close()

    for fmt in CONDITIONS:
        rows = [r["conditions"][fmt] for r in results["per_scenario"]]
        cond = results["conditions"][fmt]
        cond["vcr_mean"] = round(sum(r["vcr"] for r in rows) / len(rows), 4)
        cond["duplicate_rate"] = round(
            sum(r["duplicate_action"] for r in rows) / len(rows), 4
        )
        cond["stale_rate"] = round(sum(r["stale_claim"] for r in rows) / len(rows), 4)
        cond["recovery_time_s_mean"] = round(
            sum(r["recovery_time_s"] for r in rows) / len(rows), 4
        )
        cond["bundle_words_mean"] = round(
            sum(r["bundle_words"] for r in rows) / len(rows), 1
        )
        element_names = list(rows[0]["elements"])
        cond["element_means"] = {
            name: round(sum(r["elements"][name] for r in rows) / len(rows), 2)
            for name in element_names
        }
    out_path.write_text(json.dumps(results, indent=2))
    print(f"results: {out_path}")
    header = f"{'metric':<26}{'packet':>10}{'summary':>10}{'journal':>10}"
    print(header)
    for key in (
        "vcr_mean",
        "duplicate_rate",
        "stale_rate",
        "recovery_time_s_mean",
        "bundle_words_mean",
        "effect_count_max",
    ):
        line = " ".join(f"{results['conditions'][c][key]:>10}" for c in CONDITIONS)
        print(f"{key:<26}{line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
