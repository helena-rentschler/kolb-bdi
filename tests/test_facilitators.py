import json
import time
from dataclasses import replace

import maspy.agent
import pytest
from maspy import Admin, Belief, Goal, achieve

from agents.Communicator import Communicator
from agents.Facilitator import FacilitatorCA, FacilitatorEA, FacilitatorEC, FacilitatorOR
from agents.Orchestrator import Orchestrator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import ENV_NAME, CognitiveEnvironment
from llm.ExampleBank import load_examples
from llm.compose import build_compose_request
from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint
from tests.conftest import first_ec_objective, percept_value, speech_parts

HONEST = {"reveals_answer": False, "evidence": ""}
INTENT = "quero aprender frações"
FIRST_OBJECTIVE = "Dividir uma pizza em 4 partes iguais, comer 3 e dizer que fração foi comida"


def speech(kind="new_objective", phase="EC", text="Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?"):
    return speech_parts(text, kind, phase)


class Tutor:
    """O sistema inteiro, com o FakeLLM no lugar do modelo."""

    def __init__(self, tmp_path, responses):
        Admin().reset_instance()
        self.log_path = tmp_path / "calls.jsonl"
        self.llm = FakeLLM({CallPoint.L8J: HONEST} | responses, log_path=self.log_path)
        self.env = CognitiveEnvironment(ENV_NAME, user_id="aluno")
        self.communicator = Communicator()
        self.orchestrator = Orchestrator(llm=self.llm)
        self.facilitators = [cls(self.llm) for cls in (FacilitatorEC, FacilitatorOR, FacilitatorCA, FacilitatorEA)]
        self.agents = [self.communicator, Tracker(llm=self.llm), self.orchestrator, *self.facilitators]
        Admin().connect_to([self.communicator, self.agents[1], self.orchestrator], self.env)
        Admin().start_agents(self.agents)
        Admin().start_event.set()  # o start_system faria isso, mas ele bloqueia

    def say(self, text):
        self.communicator.add(Belief("Message_received", text))

    def tutor_lines(self):
        return [m.content for m in percept_value(self.env, "messages") if m.role == "System"]

    def wait_for(self, condition, timeout=10.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def calls(self):
        if not self.log_path.exists():
            return []
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return [call for call in map(json.loads, lines) if call["call_point"] != "L8J"]

    def stop(self):
        Admin().stop_agents(self.agents)


@pytest.fixture
def tutor(tmp_path, monkeypatch):
    # Agente ocioso só olha o ambiente a cada IDLE_WAIT; sem isso cada etapa leva 1 s.
    monkeypatch.setattr(maspy.agent, "IDLE_WAIT", 0.02)
    systems = []

    def start(responses):
        systems.append(Tutor(tmp_path, responses))
        return systems[-1]

    yield start
    for system in systems:
        system.stop()


def test_the_learning_intent_ends_with_the_first_ec_objective_delivered_to_the_student(tutor):
    system = tutor({CallPoint.L8: speech()})

    system.say(INTENT)

    assert system.wait_for(lambda: system.tutor_lines())
    assert system.tutor_lines() == ["Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?"]
    (call,) = system.calls()
    assert call["call_point"] == "L8"
    assert call["prompt_version"] == "facilitator_ec_v7"
    assert call["message_id"] == 1
    assert FIRST_OBJECTIVE in call["input"]


def test_an_objective_skipped_at_the_students_request_is_followed_by_a_skipped_speech(tutor):
    system = tutor(
        {
            CallPoint.L8: [
                speech(),
                speech("skipped", "OR", "Tudo bem, vamos olhar para outra coisa. O que você percebe numa pizza em 4 partes?"),
            ]
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)

    system.communicator.add(Belief("Finish_requested"))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    ec_call, skipped_call = system.calls()
    assert skipped_call["prompt_version"] == "facilitator_or_v7"
    assert "skipped" in skipped_call["input"]
    assert FIRST_OBJECTIVE not in skipped_call["input"]


def test_passing_to_the_next_phase_asks_for_a_new_objective_speech(tutor):
    system = tutor({CallPoint.L8: [speech(), speech("new_objective", "OR", "Olhe para a pizza dividida. O que você nota?")]})
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)

    system.orchestrator.add(Goal("select_next_kolb_phase", "new_objective"), instant=False)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.calls()[1]["prompt_version"] == "facilitator_or_v7"


def test_a_facilitator_ignores_a_request_from_another_phase(tutor):
    system = tutor({CallPoint.L8: speech()})
    request = build_compose_request("new_objective", first_ec_objective(), [])
    assert request.phase == "EC"

    system.communicator.send("Facilitator_OR", achieve, Goal("compose", ("EC", request)))
    time.sleep(0.3)

    assert system.calls() == []
    assert system.tutor_lines() == []


def test_two_close_requests_are_delivered_once_each_and_one_at_a_time(tutor):
    system = tutor({CallPoint.L8: [speech(text="Primeira fala?"), speech(text="Segunda fala?")]})
    request = build_compose_request("new_objective", first_ec_objective(), [])

    for _ in range(2):
        system.communicator.send("Facilitator_EC", achieve, Goal("compose", ("EC", request)))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert sorted(system.tutor_lines()) == ["Primeira fala?", "Segunda fala?"]
    assert system.facilitators[0].max_intentions == 1
    assert system.communicator.max_intentions == 1


def test_a_failed_llm_call_makes_the_facilitator_use_an_example_from_the_bank(tutor):
    system = tutor({CallPoint.L8: [None, None]})
    request = build_compose_request("new_objective", first_ec_objective(), [])

    system.communicator.send("Facilitator_EC", achieve, Goal("compose", ("EC", request)))

    assert system.wait_for(lambda: system.tutor_lines())
    (line,) = system.tutor_lines()
    assert line in [e.text for e in load_examples() if (e.phase, e.kind) == ("EC", "new_objective")]


def test_without_an_example_for_the_phase_and_kind_the_failure_plan_keeps_the_facilitator_working(tutor):
    system = tutor({CallPoint.L8: [None, None, speech("confirm", "OR", "O que você nota?")]})
    no_example = build_compose_request("confirm", first_ec_objective(), [])
    no_example = replace(no_example, phase="OR")
    facilitator = system.facilitators[1]

    system.communicator.send("Facilitator_OR", achieve, Goal("compose", ("OR", no_example)))
    assert system.wait_for(lambda: system.calls() and "error" in system.calls()[0])
    time.sleep(0.2)
    assert system.tutor_lines() == []

    system.communicator.send("Facilitator_OR", achieve, Goal("compose", ("OR", no_example)))
    assert system.wait_for(lambda: system.tutor_lines())
    assert facilitator.running


def test_the_speech_prompt_brings_bad_and_good_questions_of_the_subject_and_phase(tutor):
    system = tutor({CallPoint.L8: speech()})

    system.say(INTENT)

    assert system.wait_for(lambda: system.tutor_lines())
    (call,) = system.calls()
    assert "Você sabe o que é uma fração?" in call["input"]
    assert "Comparando a pizza cortada em 4" not in call["input"]  # par da fase OR


def test_closing_a_branch_opens_the_ec_of_the_next_branch(tutor):
    """Sessão 2026-12-08_191408: o aluno fechou o ramo 1 e o tutor ficou em silêncio."""
    system = tutor({CallPoint.L8: [speech(), speech()]})
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    tree = percept_value(system.env, "objective_tree")
    for leaf in tree.children[0].children[:-1]:
        system.env.markObjectiveFulfilled("Orchestrator", leaf)
    system.env.setCurrentObjective("Orchestrator", tree.children[0].children[-1])

    system.orchestrator.add(Goal("select_next_kolb_phase", "new_objective"), instant=False)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "current_goal") is tree.children[1].children[0]
    assert system.calls()[1]["prompt_version"] == "facilitator_ec_v7"


def test_after_the_last_branch_the_student_is_told_the_trail_is_over(tutor):
    from agents.Orchestrator import TRAIL_DONE

    system = tutor({CallPoint.L8: [speech()]})
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    tree = percept_value(system.env, "objective_tree")
    leaves = [leaf for branch in tree.children for leaf in branch.children]
    for leaf in leaves[:-1]:
        system.env.markObjectiveFulfilled("Orchestrator", leaf)
    system.env.setCurrentObjective("Orchestrator", leaves[-1])
    system.env.markObjectiveFulfilled("Orchestrator", leaves[-1])

    system.orchestrator.add(Goal("select_next_kolb_phase", "new_objective"), instant=False)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == TRAIL_DONE
