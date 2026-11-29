"""Demo: fresh-process resume of the Prompt 6 research pilot.

A separate process with no shared memory opens the world file the
pilot left behind and answers, from that file alone: what is the
accepted thesis, what did the new evidence affect, what is
weakened, and what is the next action. It reads the continuation
packet, not the pilot script.

Run after demo/research_pilot.py:  python demo/research_pilot_resume.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import demo_dir

from world import World, affected_by_evidence, continuation_packet, load_state
from world.research import thesis_challenge_report

PILOT_WORLD = "research-harborline"


def main() -> int:
    data_dir = demo_dir()
    work = World(PILOT_WORLD, dir=data_dir)
    print(f"Resume: new process, opened world {PILOT_WORLD!r} at {work.path}")
    print(f"verify(): {work.verify()}")

    state = load_state(work)
    packet = continuation_packet(work)
    accepted = [d for d in state.decisions if d.status == "accepted"]
    print("\nAccepted decisions (the thesis as it stands):")
    for d in accepted:
        print(f"  {d.id} [{d.status}] {d.text}")
        print(f"      why: {d.rationale}")

    report = thesis_challenge_report(state)
    print("\nChallenge report on the resumed state:")
    for row in report["unsupported_decisions"]:
        print(f"  {row['decision_id']} [{row['kind']}]: {row['detail']}")
    print(f"  proposed decisions: {report['proposed_decisions']}")
    print(f"  blocked tasks: {report['blocked_tasks']}")

    impact = affected_by_evidence(state, "ev-delay")
    print("\nWhat the new evidence ev-delay affects:")
    print(f"  decisions: {[d.id for d in impact['decisions']]}")
    print(f"  assumptions: {[a.id for a in impact['assumptions']]}")
    print(f"  tasks: {[t.id for t in impact['tasks']]}")

    print(f"\nNext action (from the continuation packet): {packet['next_action']}")
    print(f"Packet state version: {packet['state_version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
