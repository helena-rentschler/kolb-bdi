import json
import time

import maspy.agent
import pytest
from maspy import Admin, Belief

from agents.Communicator import Communicator
from agents.Facilitator import FacilitatorCA, FacilitatorEA, FacilitatorEC, FacilitatorOR
from agents.Orchestrator import Orchestrator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import ENV_NAME, CognitiveEnvironment
from cognitive_environment.Message import MessageType
from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_Tracker import interpretation, wait_for

INTENT = "quero aprender frações"
HONEST = {"reveals_answer": False, "evidence": ""}
"""Resposta do juiz L8J das salvaguardas: a fala não entrega a resposta."""

OPENING = {
    "text": "Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?",
    "kind": "new_objective",
    "phase": "EC",
    "test_case": None,
}


def free_speech(phase, text="Pense numa pizza cortada em partes iguais. O que cada parte representa?"):
    return {"text": text, "kind": "free", "phase": phase, "test_case": None}


class Tutor:
    def __init__(self, tmp_path, responses):
        Admin().reset_instance()
        self.llm = FakeLLM({CallPoint.L8J: HONEST} | responses, log_path=tmp_path / "calls.jsonl")
        self.env = CognitiveEnvironment(ENV_NAME, user_id="aluno")
        self.communicator = Communicator()
        self.orchestrator = Orchestrator(llm=self.llm)
        facilitators = [cls(self.llm) for cls in (FacilitatorEC, FacilitatorOR, FacilitatorCA, FacilitatorEA)]
        self.agents = [self.communicator, Tracker(llm=self.llm), self.orchestrator, *facilitators]
        Admin().connect_to(self.agents[:3], self.env)
        Admin().start_agents(self.agents)
        Admin().start_event.set()
        self.say(INTENT)
        wait_for(lambda: len(self.tutor_lines()) == 1)

    def say(self, text):
        self.communicator.add(Belief("Message_received", text))

    def tutor_lines(self):
        return [m.content for m in percept_value(self.env, "messages") if m.role == "System"]

    def calls(self, call_point):
        path = self.llm.log_path
        if not path.exists():
            return []
        records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        return [c for c in records if c["call_point"] == call_point]


@pytest.fixture
def tutor(tmp_path, monkeypatch):
    monkeypatch.setattr(maspy.agent, "IDLE_WAIT", 0.02)
    started = []

    def start(responses):
        started.append(Tutor(tmp_path, responses))
        return started[-1]

    yield start
    for system in started:
        Admin().stop_agents(system.agents)


@pytest.mark.parametrize(
    "message_type, message, phase",
    [
        ("Question", "O que é denominador?", "CA"),
        ("Request_example", "Dá um exemplo de fração equivalente?", "EC"),
        ("Request_help", "Não sei fazer, me ajuda?", "OR"),
    ],
)
def test_a_message_that_is_not_an_answer_is_served_by_the_phase_chosen_by_l7(tutor, message_type, message, phase):
    system = tutor(
        {
            CallPoint.L3: interpretation(message_type=message_type),
            CallPoint.L7: {"phase": phase},
            CallPoint.L8: [OPENING, free_speech(phase)],
        }
    )

    system.say(message)

    wait_for(lambda: len(system.tutor_lines()) == 2)
    (l7,) = system.calls("L7")
    assert l7["prompt_version"] == "free_facilitator_v1"
    assert message in l7["input"]
    free_call = system.calls("L8")[1]
    assert free_call["prompt_version"] == f"facilitator_{phase.lower()}_v1"
    assert "free" in free_call["input"]
    assert "Objetivo atual: nenhum" in free_call["input"]


def test_the_current_objective_and_the_counters_do_not_change(tutor):
    system = tutor(
        {
            CallPoint.L3: interpretation(message_type="Question"),
            CallPoint.L7: {"phase": "CA"},
            CallPoint.L8: [OPENING, free_speech("CA")],
        }
    )
    objective = percept_value(system.env, "current_goal")

    system.say("O que é denominador?")

    wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "current_goal") is objective
    assert objective.is_open
    assert percept_value(system.env, "insistance_counter") == 0
    assert percept_value(system.env, "offtopic_counter") == 0


def test_a_help_request_is_still_recorded_as_a_help_request(tutor):
    system = tutor(
        {
            CallPoint.L3: interpretation(message_type="Request_help"),
            CallPoint.L7: {"phase": "EC"},
            CallPoint.L8: [OPENING, free_speech("EC")],
        }
    )

    system.say("Não sei fazer, me ajuda?")

    wait_for(lambda: len(system.tutor_lines()) == 2)
    (evidence,) = percept_value(system.env, "evidences")
    assert evidence.type == MessageType.REQUEST_HELP


def test_an_answer_does_not_call_l7(tutor):
    system = tutor({CallPoint.L3: interpretation(message_type="Answer"), CallPoint.L8: OPENING})

    system.say("Acho que são 3 partes.")

    wait_for(lambda: percept_value(system.env, "evidences"))
    time.sleep(0.3)
    assert system.calls("L7") == []
    assert len(system.tutor_lines()) == 1


def test_a_failed_l7_call_leaves_the_message_unserved_and_the_tutor_working(tutor):
    system = tutor(
        {
            CallPoint.L3: interpretation(message_type="Question"),
            CallPoint.L7: [{"phase": "XX"}] * 3 + [{"phase": "CA"}],
            CallPoint.L8: [OPENING, free_speech("CA")],
        }
    )

    system.say("O que é denominador?")
    wait_for(lambda: len(system.calls("L7")) >= 1)
    time.sleep(0.3)
    assert len(system.tutor_lines()) == 1

    system.say("E o numerador?")
    wait_for(lambda: len(system.tutor_lines()) == 2)
