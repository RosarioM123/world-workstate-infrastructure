"""Investment research pilot: the Prompt 6 workflow over handoff state.

The workflow the sequence plan names, as pure functions over
:class:`~world.handoff.AgentState` plus the shipped save and load
path: start a research project, collect evidence, evaluate
assumptions, challenge the thesis, approve decisions as a human,
resume in a fresh process, and flag everything new evidence
affects. Nothing here calls a model or fetches market data; the
roles in the demo are scripted, and the pilot measures whether the
workflow mechanics hold, not whether any investment conclusion is
right.

Mapping onto the handoff model (``docs/state-model.md``):

- the company and objective become the state objective;
- research questions become ``open_questions`` (strings: the
  Question entity is still proposed-only, Prompt 3 section 8);
- the thesis is one Decision, starting ``"proposed"`` until a human
  approves it;
- bull and bear cases are Assumptions, with the case named in the
  text, because a case is a scenario taken as true without full
  evidence, not a decision;
- valuation artifacts are Evidence with kind ``"valuation"`` whose
  source is a reference to the artifact file: WORLD stores the
  reference, not the artifact (no Artifact entity exists, Prompt 3
  deferred it);
- research tasks are Tasks with owners and ``serves`` links to the
  decisions or assumptions they serve, which is what lets
  :func:`affected_by_evidence` flag tasks.

Human approval is a convention, not a verified identity: approving
a decision means saving a new version with its status moved from
``"proposed"`` to ``"accepted"`` and the actor recorded as
``"human-reviewer"``. Actor is self-asserted everywhere in WORLD,
so no actor string can prove a human approved anything; the
approval is a status change on the record, and the demo says so.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .handoff import AgentState, Assumption, Decision, Evidence, Task

__all__ = [
    "affected_by_evidence",
    "approve_decision",
    "new_research_project",
    "thesis_challenge_report",
]

#: Actor string the demo records for the human approval step. A
#: convention only: actor is self-asserted, so this string proves
#: nothing about who approved.
HUMAN_REVIEWER_ACTOR = "human-reviewer"


def _require_state(state: Any) -> AgentState:
    if not isinstance(state, AgentState):
        raise TypeError(f"state must be an AgentState, got {type(state).__name__}")
    return state


def _require_str(value: Any, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string, got {type(value).__name__}")
    return value


#: Fixed ids the project builder assigns, so the demo and the tests
#: can name the thesis, the cases, and the valuation without guessing.
THESIS_ID = "thesis"
BULL_CASE_ID = "bull-case"
BEAR_CASE_ID = "bear-case"
VALUATION_ID = "valuation-1"


def new_research_project(
    *,
    company: str,
    objective: str,
    research_questions: list[str] | None = None,
    thesis: str,
    thesis_rationale: str = "",
    bull_case: str,
    bear_case: str,
    valuation: tuple[str, str] | None = None,
    tasks: list[Task] | None = None,
) -> AgentState:
    """Build the starting state of one investment research project.

    The thesis starts ``"proposed"``: it becomes ``"accepted"`` only
    when a human approves it (see :func:`approve_decision`). The
    bull and bear cases are assumptions whose text names the case.
    ``valuation`` is ``(claim, source)`` for the valuation artifact;
    the source is a reference to the file, not the file itself.
    ``tasks`` are used as given, so callers set owners and
    ``serves`` links on them.
    """
    _require_str(company, "company")
    _require_str(objective, "objective")
    if research_questions is not None:
        if isinstance(research_questions, (str, bytes)) or not isinstance(
            research_questions, (list, tuple)
        ):
            raise TypeError(
                "research_questions must be a list or tuple of strings, "
                f"got {type(research_questions).__name__}"
            )
        for question in research_questions:
            if not isinstance(question, str):
                raise TypeError(
                    "research_questions entries must be strings, "
                    f"got {type(question).__name__}"
                )
    evidence: list[Evidence] = []
    if valuation is not None:
        if isinstance(valuation, (str, bytes)) or not isinstance(
            valuation, (list, tuple)
        ):
            raise TypeError(
                "valuation must be a (claim, source) pair, "
                f"got {type(valuation).__name__}"
            )
        if len(valuation) != 2:
            raise ValueError(
                f"valuation must be a (claim, source) pair, got {len(valuation)} items"
            )
        claim, source = valuation
        _require_str(claim, "valuation claim")
        _require_str(source, "valuation source")
        evidence.append(
            Evidence(claim=claim, source=source, id=VALUATION_ID, kind="valuation")
        )
    return AgentState(
        objective=f"Research {company}: {objective}",
        decisions=[
            Decision(
                text=thesis,
                rationale=thesis_rationale,
                id=THESIS_ID,
                status="proposed",
            )
        ],
        evidence=evidence,
        open_questions=list(research_questions or []),
        next_actions=[],
        assumptions=[
            Assumption(text=f"Bull case: {bull_case}", id=BULL_CASE_ID),
            Assumption(text=f"Bear case: {bear_case}", id=BEAR_CASE_ID),
        ],
        tasks=list(tasks or []),
    )


def approve_decision(state: AgentState, decision_id: str) -> AgentState:
    """Approve one decision: ``"proposed"`` to ``"accepted"``.

    Pure function; the input is not mutated. The caller saves the
    returned state with actor :data:`HUMAN_REVIEWER_ACTOR` for the
    approval to enter the version log. Raises KeyError for an
    unknown id and ValueError when the decision is not proposed:
    only a proposed decision can be approved, so an already
    accepted, superseded, or reversed decision is never silently
    re-approved.
    """
    _require_state(state)
    _require_str(decision_id, "decision_id")
    out = deepcopy(state)
    match = next((d for d in out.decisions if d.id == decision_id), None)
    if match is None:
        raise KeyError(f"no decision with id {decision_id!r} in this state")
    if match.status != "proposed":
        raise ValueError(
            f"decision {decision_id!r} is {match.status!r}, not proposed: "
            "only a proposed decision can be approved"
        )
    match.status = "accepted"
    return out


def _support_status(state: AgentState, decision: Decision) -> tuple[str, str]:
    """Support status of one live decision in a state.

    Mirrors :func:`world.provenance.unsupported_conclusions` over a
    single state snapshot instead of a loaded world: ``"supported"``,
    ``"no_evidence"``, ``"evidence_missing"``,
    ``"evidence_challenged"``, or
    ``"weakened_by_invalidated_assumption"``. Non-live decisions
    (superseded, reversed) are not judged here; callers skip them.
    """
    from .provenance import _challenged_evidence

    claims_by_id = {c.id: c for c in state.claims if c.id}
    cited: list[str] = list(decision.evidence_ids)
    for cid in decision.claim_ids:
        claim = claims_by_id.get(cid)
        if claim is not None:
            cited.extend(claim.evidence_ids)
    if not cited:
        return "no_evidence", "decision cites no evidence"
    evidence_ids = {e.id for e in state.evidence if e.id}
    missing: list[str] = []
    for eid in cited:
        if eid not in evidence_ids and eid not in missing:
            missing.append(eid)
    if missing:
        return (
            "evidence_missing",
            "cited evidence no longer in state: " + ", ".join(missing),
        )
    challenged_map = _challenged_evidence(state)
    challenged = [
        f"{eid} (contradicted by {challenger} on claim {claim_id})"
        for eid in dict.fromkeys(cited)
        if (hit := challenged_map.get(eid)) is not None
        for challenger, claim_id in [hit]
    ]
    if challenged:
        return (
            "evidence_challenged",
            "cited evidence is contradicted: " + "; ".join(challenged),
        )
    invalidated = {
        a.validated_by
        for a in state.assumptions
        if a.status == "invalidated" and a.validated_by
    }
    weakened = [eid for eid in decision.evidence_ids if eid in invalidated]
    if weakened:
        return (
            "weakened_by_invalidated_assumption",
            "cited evidence validated an assumption that is now "
            "invalidated: " + ", ".join(weakened),
        )
    return "supported", ""


def thesis_challenge_report(state: AgentState) -> dict[str, Any]:
    """What a challenger should attack in this research state.

    A structured view for the role the prompt calls the third agent:
    unsupported live decisions (same rules as
    :func:`world.provenance.unsupported_conclusions`), decisions
    still ``"proposed"`` and therefore unapproved, low-confidence
    active assumptions, invalidated assumptions, open questions,
    and blocked tasks. An empty report means the state has no
    flagged weakness under these rules, not that the thesis is
    right: the report lists what is undefended, it does not judge
    whether the defended parts are true.
    """
    _require_state(state)
    return {
        "unsupported_decisions": [
            {
                "decision_id": d.id,
                "text": d.text,
                "kind": kind,
                "detail": detail,
            }
            for d in state.decisions
            if d.status in ("accepted", "proposed")
            for kind, detail in [_support_status(state, d)]
            if kind != "supported"
        ],
        "proposed_decisions": [d.id for d in state.decisions if d.status == "proposed"],
        "low_confidence_assumptions": [
            a.id
            for a in state.assumptions
            if a.confidence == "low" and a.status == "active"
        ],
        "invalidated_assumptions": [
            a.id for a in state.assumptions if a.status == "invalidated"
        ],
        "open_questions": list(state.open_questions),
        "blocked_tasks": [t.id for t in state.tasks if t.status == "blocked"],
    }


def affected_by_evidence(state: AgentState, evidence_id: str) -> dict[str, list[Any]]:
    """Everything one new evidence item affects, in this state.

    Directly affected: decisions citing the evidence id, and
    assumptions it validated. Then the effect spreads along the
    links the state already records: decisions superseding an
    affected decision, tasks serving any affected decision or
    assumption, tasks depending on an affected task, and subtasks
    of an affected task. Each list is in state order, with no
    duplicates. Raises KeyError when no evidence item in the state
    carries the id: flagging an unknown item would silently report
    nothing affected.

    The caller decides what to do with the flag: this function
    reports the blast radius, it does not change any status.
    """
    _require_state(state)
    _require_str(evidence_id, "evidence_id")
    if not any(e.id == evidence_id for e in state.evidence):
        raise KeyError(f"no evidence with id {evidence_id!r} in this state")

    affected_decisions: set[str] = {
        d.id for d in state.decisions if evidence_id in d.evidence_ids
    }
    affected_assumptions: set[str] = {
        a.id for a in state.assumptions if a.validated_by == evidence_id
    }
    changed = True
    while changed:
        changed = False
        for d in state.decisions:
            if d.supersedes in affected_decisions and d.id not in affected_decisions:
                affected_decisions.add(d.id)
                changed = True
    affected_tasks: set[str] = {
        t.id
        for t in state.tasks
        if t.id and set(t.serves) & (affected_decisions | affected_assumptions)
    }
    changed = True
    while changed:
        changed = False
        for t in state.tasks:
            if not t.id or t.id in affected_tasks:
                continue
            if set(t.depends_on) & affected_tasks or t.parent_id in affected_tasks:
                affected_tasks.add(t.id)
                changed = True
    return {
        "decisions": [d for d in state.decisions if d.id in affected_decisions],
        "assumptions": [a for a in state.assumptions if a.id in affected_assumptions],
        "tasks": [t for t in state.tasks if t.id in affected_tasks],
    }
