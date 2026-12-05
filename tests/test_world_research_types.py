"""Prompt 8 research pilot entry-point validation tests.

The research workflow functions are pure functions over AgentState
that other agents call. Wrong argument types used to be silently
reinterpreted: a bare string ``research_questions`` iterated
character by character, and a two-character string ``valuation``
unpacked into a one-letter claim and source.
"""

import pytest

from world.research import (
    affected_by_evidence,
    approve_decision,
    new_research_project,
    thesis_challenge_report,
)


def _project(**overrides):
    kwargs = {
        "company": "Acme",
        "objective": "Decide whether to invest",
        "thesis": "Acme wins on cost",
        "bull_case": "Margins expand",
        "bear_case": "Inputs stay expensive",
    }
    kwargs.update(overrides)
    return new_research_project(**kwargs)


def test_state_arguments_reject_non_agent_state():
    for bad in (None, {"objective": "x"}, "state"):
        with pytest.raises(TypeError, match="state must be an AgentState"):
            approve_decision(bad, "thesis")
        with pytest.raises(TypeError, match="state must be an AgentState"):
            thesis_challenge_report(bad)
        with pytest.raises(TypeError, match="state must be an AgentState"):
            affected_by_evidence(bad, "E1")


def test_id_arguments_reject_non_strings():
    state = _project()
    with pytest.raises(TypeError, match="decision_id must be a string"):
        approve_decision(state, 3)
    with pytest.raises(TypeError, match="evidence_id must be a string"):
        affected_by_evidence(state, None)


def test_builder_rejects_non_string_company_and_objective():
    with pytest.raises(TypeError, match="company must be a string"):
        _project(company=3)
    with pytest.raises(TypeError, match="objective must be a string"):
        _project(objective=None)


def test_builder_rejects_bare_string_research_questions():
    with pytest.raises(TypeError, match="research_questions must be a list or tuple"):
        _project(research_questions="why?")
    with pytest.raises(TypeError, match="research_questions entries must be strings"):
        _project(research_questions=[1])


def test_builder_rejects_malformed_valuation():
    with pytest.raises(TypeError, match="valuation must be a \\(claim, source\\) pair"):
        _project(valuation="ab")
    with pytest.raises(
        ValueError, match="valuation must be a \\(claim, source\\) pair"
    ):
        _project(valuation=("claim",))
    with pytest.raises(TypeError, match="valuation claim must be a string"):
        _project(valuation=(3, "source"))
    with pytest.raises(TypeError, match="valuation source must be a string"):
        _project(valuation=("claim", 3))
