"""Minimal WORLD handoff example. Works right after ``pip install .``.

Run:
    python examples/handoff_quickstart.py

Agent A records its work as a typed handoff state, saves it, and
exits. Agent B, in the same script but with no shared handle, loads
the state by world name alone and continues from the continuation
packet. Uses a throwaway directory (not ~/.world) so the example is
self-contained and leaves nothing behind in your home directory.
"""

import os
import tempfile

os.environ.setdefault("WORLD_DIR", tempfile.mkdtemp(prefix="world-example-"))

from world import (
    AgentState,
    Decision,
    Evidence,
    Task,
    World,
    continuation_packet,
    load_state,
    render_packet_text,
    save_state,
)
from world.handoff import Assumption  # not yet a top-level export (open D-8)


def agent_a() -> None:
    state = AgentState(
        objective="Draft the Q3 research memo on Acme Corp",
        decisions=[
            Decision(
                text="Source yield data from SEC filings only",
                rationale="Press releases restate filings with a lag",
                id="d-source",
                evidence_ids=["ev-sec"],
            )
        ],
        evidence=[
            Evidence(
                claim="Acme 10-Q reports yield of 4.2 percent",
                source="SEC EDGAR, Acme 10-Q",
                id="ev-sec",
                kind="document",
            )
        ],
        assumptions=[
            Assumption(
                text="Yields stabilize by Q3",
                id="a-yields",
                confidence="medium",
            )
        ],
        tasks=[
            Task(
                title="Draft the memo",
                id="t-draft",
                owner="agent-a",
                serves=["d-source"],
            )
        ],
        open_questions=["Foundry breakeven date?"],
        next_actions=["Draft the memo"],
    )
    seq = save_state("example-handoff", state, actor="agent-a", note="phase 1")
    work = World("example-handoff")
    work.checkpoint("end-of-phase-1")
    print(f"agent A saved version {seq} and checkpointed it")


def agent_b() -> None:
    # No shared handle, no prior conversation: the world name is all
    # the successor needs.
    state = load_state("example-handoff")
    print(f"agent B loaded objective: {state.objective}")
    packet = continuation_packet("example-handoff")
    print(f"packet pinned to state version {packet['state_version']}")
    print(render_packet_text(packet))
    print(f"chain valid: {World('example-handoff').verify()}")


def main() -> None:
    agent_a()
    agent_b()


if __name__ == "__main__":
    main()
