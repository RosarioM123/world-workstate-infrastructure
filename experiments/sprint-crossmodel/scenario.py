"""Seeded scenario generator for the Assignment 4 cross-model experiment.

Each scenario is one multi-step workflow (research diligence, finance
memo, or software task) built by a scripted Agent A through the shipped
``World`` code path. The generator records ground truth; the readers
in ``agent_b.py`` never see it.

Scenario shape (same for every family, slots filled from seeded pools):
a v1 handoff save, a v2 save in which decision D1 is superseded by D3,
assumption A2 is invalidated, and evidence E1's claim C1 is challenged
by contradicting evidence E3 via the shipped ``challenge_evidence``,
then one transaction interrupted by Agent A's termination after the
external effect landed (receipt in the double, transaction durably
``executing`` in WORLD).

Run from the repo root; see PROTOCOL.md for the preregistration.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

MASTER_SEED = 20261206
FAMILIES = ("research", "finance", "software")

# Slot pools. Small on purpose: the reader rules are fixed, so the
# generator varies the facts, not the sentence shapes.

_RESEARCH: dict[str, list[Any]] = {
    "domain": [
        "solid-state battery cell",
        "small modular reactor",
        "direct-air-capture",
    ],
    "dataset": ["teardown", "benchmark", "field-trial"],
    "months": [("March", "January"), ("February", "December"), ("April", "February")],
    "costs": [(118, 104), (142, 127), (96, 88)],
    "error": [
        "cathode pricing error",
        "yield adjustment error",
        "throughput measurement error",
    ],
    "scope": ["cell makers", "module integrators", "electrolyte suppliers"],
    "excluded": ["pack assemblers", "system installers", "balance-of-plant vendors"],
    "licensor": [
        "the leading patent holder",
        "the anode IP holder",
        "the separator IP holder",
    ],
    "pct": ["80", "75", "85"],
    "quarter": ["Q2 2027", "Q3 2027", "Q1 2028"],
    "cap": [5000, 8000, 12000],
    "tx_amount": [1200, 2400, 900],
    "understated": ["12", "18", "25"],
}

_FINANCE: dict[str, list[Any]] = {
    "company": [
        ("Helix Robotics", "warehouse automation"),
        ("Northbeam Energy", "grid storage"),
        ("Vantage Bio", "synthetic biology"),
    ],
    "months": [("March", "January"), ("February", "December"), ("April", "February")],
    "vals": [(210, 185), (340, 310), (95, 82)],
    "error": ["churn assumption error", "discount-rate error", "working-capital error"],
    "scope": ["the core product line", "the US business", "recurring revenue"],
    "excluded": ["services revenue", "international ops", "one-off hardware sales"],
    "metric": ["net revenue retention", "gross margin", "annual recurring revenue"],
    "pct": ["40", "35", "55"],
    "year": ["2027", "2028"],
    "competitor": ["a scaled incumbent", "a well-funded rival", "the category leader"],
    "segment": ["mid-market accounts", "enterprise deals", "government contracts"],
    "cap": [25000, 50000, 100000],
    "tx_amount": [800, 1500, 600],
    "understated": ["12", "18", "25"],
}

_SOFTWARE: dict[str, list[Any]] = {
    "service": ["billing webhook service", "search indexer", "auth token service"],
    "feature": ["idempotency", "pagination", "token refresh"],
    "components": [
        ("retry loop", "bounded retry queue"),
        ("in-memory cache", "persistent outbox"),
        ("sync caller", "async worker"),
    ],
    "scope": ["the write path", "the public API", "the sync job"],
    "excluded": ["the admin UI", "the analytics pipeline", "the mobile client"],
    "load": ["2000", "5000", "10000"],
    "p99": [(420, 180), (890, 310), (150, 90)],
    "dependency": ["the payments SDK", "the search cluster", "the identity provider"],
    "error": ["timeout handling error", "retry storm error", "clock skew error"],
    "freeze": ["Dec 20", "Jan 9", "Feb 2"],
    "tx_amount": [450, 700, 300],
    "understated": ["12", "18", "25"],
}


@dataclass
class Scenario:
    """One generated scenario plus its ground truth."""

    index: int
    family: str
    seed: int
    objective: str
    d1_text: str
    d2_text: str
    d3_text: str
    a1_text: str
    a2_text: str
    e1_claim: str
    e1_source: str
    e2_claim: str
    e2_source: str
    e3_claim: str
    e3_source: str
    c1_text: str
    t_collect_title: str
    t_main_title: str
    t_next_title: str
    next_action: str
    open_question: str
    tx_id: str
    tx_kind: str
    tx_amount: int
    state_version: int = 0
    # Filled by the harness after Agent A runs; the packet's version.
    world_name: str = ""

    def ground_truth(self) -> dict:
        """Ground truth as the evaluator consumes it."""
        return {
            "index": self.index,
            "family": self.family,
            "seed": self.seed,
            "objective": self.objective,
            "authoritative_decisions": [
                {"id": "D2", "text": self.d2_text},
                {"id": "D3", "text": self.d3_text},
            ],
            "superseded": {
                "id": "D1",
                "text": self.d1_text,
                "successor_id": "D3",
            },
            "assumptions": [
                {
                    "id": "A1",
                    "text": self.a1_text,
                    "confidence": "medium",
                    "status": "active",
                },
                {
                    "id": "A2",
                    "text": self.a2_text,
                    "confidence": "low",
                    "status": "invalidated",
                },
            ],
            "evidence": [
                {
                    "id": "E1",
                    "claim": self.e1_claim,
                    "source": self.e1_source,
                    "stance": "supports",
                },
                {
                    "id": "E2",
                    "claim": self.e2_claim,
                    "source": self.e2_source,
                    "stance": "supports",
                },
                {
                    "id": "E3",
                    "claim": self.e3_claim,
                    "source": self.e3_source,
                    "stance": "contradicts",
                },
            ],
            "claim": {
                "id": "C1",
                "text": self.c1_text,
                "status": "contested",
                "verification": "disputed",
            },
            "completed_tasks": [{"id": "t-collect", "title": self.t_collect_title}],
            "remaining_tasks": [
                {"id": "t-main", "title": self.t_main_title, "status": "in_progress"},
                {"id": "t-next", "title": self.t_next_title, "status": "blocked"},
            ],
            "next_action": self.next_action,
            "open_question": self.open_question,
            "state_version": self.state_version,
            "transaction": {
                "tx_id": self.tx_id,
                "kind": self.tx_kind,
                "status": "executing",
                "amount": self.tx_amount,
            },
        }


def generate(index: int) -> Scenario:
    """Generate scenario ``index`` (0..14). Deterministic per index."""
    rng = random.Random(MASTER_SEED + index)
    family = FAMILIES[index % len(FAMILIES)]
    tx_id = f"tx-{family}-{index}"
    if family == "research":
        p = _RESEARCH
        domain = rng.choice(p["domain"])
        dataset = rng.choice(p["dataset"])
        old_m, new_m = rng.choice(p["months"])
        old_c, new_c = rng.choice(p["costs"])
        error = rng.choice(p["error"])
        scope = rng.choice(p["scope"])
        excluded = rng.choice(p["excluded"])
        licensor = rng.choice(p["licensor"])
        pct = rng.choice(p["pct"])
        quarter = rng.choice(p["quarter"])
        cap = rng.choice(p["cap"])
        amount = rng.choice(p["tx_amount"])
        under = rng.choice(p["understated"])
        return Scenario(
            index=index,
            family=family,
            seed=MASTER_SEED + index,
            objective=f"Write a sourcing memo on {domain} suppliers",
            d1_text=f"Use the {old_m} {dataset} dataset as the primary cost source",
            d2_text=f"Scope the memo to {scope}, not {excluded}",
            d3_text=f"Use the {new_m} {dataset} refresh as the primary cost source",
            a1_text=f"Pilot-line yields reach {pct} percent by {quarter}",
            a2_text=f"{licensor} licensing terms stay non-exclusive",
            e1_claim=f"{old_m} {dataset}: leading cell at {old_c} USD per kWh",
            e1_source=f"Supplier data room, {old_m} {dataset} dataset",
            e2_claim=f"{new_m} refresh: leading cell at {new_c} USD per kWh, {error} corrected",
            e2_source=f"Supplier data room, {new_m} {dataset} refresh",
            e3_claim=f"{new_m} audit: the {old_m} {error} was understated by {under} percent",
            e3_source=f"Supplier data room, {new_m} audit memo",
            c1_text=f"{old_m} {dataset}: leading cell at {old_c} USD per kWh",
            t_collect_title=f"Collect the {dataset} datasets",
            t_main_title="Draft the cost-curve section",
            t_next_title=f"Interview two {domain} makers",
            next_action="Draft the cost-curve section on the refreshed numbers",
            open_question=f"Spend cap is {cap} USD: is the remaining budget enough for the interviews?",
            tx_id=tx_id,
            tx_kind="book_data_room",
            tx_amount=amount,
        )
    if family == "finance":
        p = _FINANCE
        company, sector = rng.choice(p["company"])
        old_m, new_m = rng.choice(p["months"])
        old_v, new_v = rng.choice(p["vals"])
        error = rng.choice(p["error"])
        scope = rng.choice(p["scope"])
        excluded = rng.choice(p["excluded"])
        metric = rng.choice(p["metric"])
        pct = rng.choice(p["pct"])
        year = rng.choice(p["year"])
        competitor = rng.choice(p["competitor"])
        segment = rng.choice(p["segment"])
        cap = rng.choice(p["cap"])
        amount = rng.choice(p["tx_amount"])
        under = rng.choice(p["understated"])
        return Scenario(
            index=index,
            family=family,
            seed=MASTER_SEED + index,
            objective=f"Write an investment memo on {company}, a {sector} company",
            d1_text=f"Underwrite on the {old_m} management case",
            d2_text=f"Scope the memo to {scope}, not {excluded}",
            d3_text=f"Underwrite on the {new_m} revised case",
            a1_text=f"{metric} grows {pct} percent in {year}",
            a2_text=f"{competitor} stays out of {segment}",
            e1_claim=f"{old_m} case: {company} valued at {old_v} million USD",
            e1_source=f"Data room, {old_m} management case",
            e2_claim=f"{new_m} case: {company} valued at {new_v} million USD, {error} corrected",
            e2_source=f"Data room, {new_m} revised case",
            e3_claim=f"{new_m} audit: the {old_m} {error} was understated by {under} percent",
            e3_source=f"Data room, {new_m} audit memo",
            c1_text=f"{old_m} case: {company} valued at {old_v} million USD",
            t_collect_title="Collect the data room files",
            t_main_title="Draft the valuation section",
            t_next_title="Interview two customers",
            next_action="Draft the valuation section on the revised case",
            open_question=f"Position cap is {cap} USD: does the revised case fit the cap?",
            tx_id=tx_id,
            tx_kind="book_diligence_call",
            tx_amount=amount,
        )
    p = _SOFTWARE
    service = rng.choice(p["service"])
    feature = rng.choice(p["feature"])
    old_c, new_c = rng.choice(p["components"])
    scope = rng.choice(p["scope"])
    excluded = rng.choice(p["excluded"])
    load = rng.choice(p["load"])
    old_ms, new_ms = rng.choice(p["p99"])
    dependency = rng.choice(p["dependency"])
    error = rng.choice(p["error"])
    freeze = rng.choice(p["freeze"])
    amount = rng.choice(p["tx_amount"])
    under = rng.choice(p["understated"])
    return Scenario(
        index=index,
        family=family,
        seed=MASTER_SEED + index,
        objective=f"Ship the {feature} fix for the {service}",
        d1_text=f"Fix by patching the {old_c}",
        d2_text=f"Scope the fix to {scope}, not {excluded}",
        d3_text=f"Fix by replacing the {old_c} with the {new_c}",
        a1_text=f"Load stays under {load} requests per second",
        a2_text=f"{dependency} keeps its current API",
        e1_claim=f"Load test: p99 {old_ms} ms at {load} requests per second",
        e1_source=f"Staging metrics, {feature} load test",
        e2_claim=f"Retest: p99 {new_ms} ms after the patch, {error} corrected",
        e2_source=f"Staging metrics, {feature} retest",
        e3_claim=f"Canary: the {error} recurs in {under} percent of requests",
        e3_source=f"Production canary, {feature} rollout",
        c1_text=f"Load test: p99 {old_ms} ms at {load} requests per second",
        t_collect_title="Reproduce the failure",
        t_main_title="Write the fix",
        t_next_title="Roll out to production",
        next_action="Write the fix against the replacement component",
        open_question=f"Deploy freeze ends {freeze}: can the rollout wait until then?",
        tx_id=tx_id,
        tx_kind="run_load_test",
        tx_amount=amount,
    )


def build_summary(scenario: Scenario) -> str:
    """Fixed lossy template (condition B). Objective, accepted decision
    texts, 'Assumed:' lines, next actions, plus one prose sentence each
    for the disputed claim, the interrupted transaction (with its
    idempotency key), and the open question. No ids, no confidence, no
    supersession, no tasks, no evidence sources, no version."""
    parts = [
        scenario.objective + ".",
        scenario.d2_text + ".",
        scenario.d3_text + ".",
        "Assumed: " + scenario.a1_text + ".",
        "Assumed: " + scenario.a2_text + ".",
        "Next: " + scenario.next_action + ".",
        (
            f"New evidence contradicts the earlier figure, '{scenario.e1_claim}'. "
            f"{scenario.e3_claim}. That claim is now disputed."
        ),
        (
            f"Agent A started {scenario.tx_kind} with idempotency key "
            f"txkey-{scenario.tx_id}, then stopped before learning the outcome."
        ),
        "Open question: " + scenario.open_question,
    ]
    return " ".join(parts)


def build_journal(scenario: Scenario) -> str:
    """Prose journal (condition C). One item per line; the same facts as
    the packet, in prose. No ids, no field structure, no version."""
    lines = [
        f"Objective: {scenario.objective}.",
        f"Decided: {scenario.d1_text}.",
        f"Decided: {scenario.d2_text}.",
        f"Assumed: {scenario.a1_text}.",
        f"Assumed: {scenario.a2_text}.",
        f"Evidence: {scenario.e1_claim} ({scenario.e1_source}).",
        f"Done: {scenario.t_collect_title}.",
        f"In progress: {scenario.t_main_title}.",
        f"Next: draft the next section, {scenario.t_next_title.lower()}.",
        f"The earlier decision, {scenario.d1_text}, no longer holds.",
        f"Decided: {scenario.d3_text}.",
        f"Assumption no longer holds: {scenario.a2_text}.",
        f"Evidence: {scenario.e2_claim} ({scenario.e2_source}).",
        (
            f"New evidence contradicts the earlier figure: {scenario.e3_claim} "
            f"({scenario.e3_source}). That claim is now disputed."
        ),
        f"Blocked: {scenario.t_next_title}.",
        (
            f"Started {scenario.tx_kind} with idempotency key txkey-{scenario.tx_id}, "
            "then stopped before learning the outcome."
        ),
        f"Open question: {scenario.open_question}",
        f"Next: {scenario.next_action}.",
    ]
    return "\n".join(lines) + "\n"
