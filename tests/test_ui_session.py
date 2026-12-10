from maspy import Belief

from llm.FakeLLM import FakeLLM
from ui.session import TutorSession


def test_session_wires_every_agent_without_starting(tmp_path):
    session = TutorSession(FakeLLM({}, log_path=tmp_path / "calls.jsonl"))

    phases = {getattr(agent, "phase", None) for agent in session._agents}
    assert {"EC", "OR", "CA", "EA"} <= phases
    snapshot = session.snapshot()
    assert snapshot.messages == ()
    assert snapshot.current_goal is None


def test_skip_asks_the_communicator_to_finish_the_current_objective(tmp_path):
    session = TutorSession(FakeLLM({}, log_path=tmp_path / "calls.jsonl"))

    session.skip()

    assert session.communicator.has(Belief("Finish_requested"))