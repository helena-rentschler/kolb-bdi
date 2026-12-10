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
from tests.conftest import percept_value, speech_parts
from tests.test_Tracker import interpretation, wait_for

INTENT = "quero aprender frações"
HONEST = {"reveals_answer": False, "evidence": ""}
"""Resposta do juiz L8J das salvaguardas: a fala não entrega a resposta."""

OPENING = speech_parts(
    "Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?", "new_objective", "EC"
)


def free_speech(phase, text="Pense numa pizza cortada em partes iguais. O que cada parte representa?"):
    return speech_parts(text, "free", phase)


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
    assert free_call["prompt_version"] == f"facilitator_{phase.lower()}_v7"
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


HINT = speech_parts("Pense em quantas partes a pizza tem. Quantas você comeria?", "relieve_load", "CA")


def test_a_help_request_gets_a_hint_on_the_current_objective(tutor):
    """Sessão 7: o aluno pediu "me dá uma dica?" e o L7 devolveu a mesma pergunta num cenário novo."""
    system = tutor({CallPoint.L3: interpretation(message_type="Request_help"), CallPoint.L8: [OPENING, HINT]})
    objective = percept_value(system.env, "current_goal")

    system.say("Não sei fazer, me dá uma dica?")

    wait_for(lambda: len(system.tutor_lines()) == 2)
    assert not system.calls("L7")
    hint_call = system.calls("L8")[1]
    assert "relieve_load" in hint_call["input"]
    assert objective.description in hint_call["input"]
    assert percept_value(system.env, "current_goal") is objective


def test_a_help_request_is_still_recorded_as_a_help_request(tutor):
    system = tutor({CallPoint.L3: interpretation(message_type="Request_help"), CallPoint.L8: [OPENING, HINT]})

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
    assert all('"free"' not in c["input"] and "Tipo de fala: free" not in c["input"] for c in system.calls("L8"))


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


def test_a_hint_aims_at_the_misconception_the_student_still_holds(tutor):
    """Sessão 13: o aluno disse "1/4 é maior que 1/2 porque 4 é maior que 2"; a pista veio do grafo
    ("comparação de frações: determinar qual é maior") e não tocou na ideia errada."""
    from tests.test_Tracker import hit

    wrong = "1/4 é maior que 1/2 porque 4 é maior que 2"
    belief = "acha que o denominador maior faz a fração maior"
    system = tutor(
        {
            CallPoint.L3: [
                interpretation(misconceptions=[hit("new", wrong, description=belief)]),
                interpretation(message_type="Request_help"),
            ],
            CallPoint.L4: {"fulfilled": False, "quote": wrong, "missing": ""},
            CallPoint.L8: [OPENING, speech_parts("Pense em duas pizzas. Qual pedaço é maior?", "clarify", "EC"),
                           speech_parts("Pense em duas pizzas. Qual pedaço é maior?", "insist", "EC"), HINT],
        }
    )

    system.say(wrong)
    wait_for(lambda: len(system.tutor_lines()) == 2)
    system.say("não sei, me dá uma dica?")
    wait_for(lambda: any("do pedido: relieve_load" in c["input"] for c in system.calls("L8")))

    (hint_call,) = [c for c in system.calls("L8") if "do pedido: relieve_load" in c["input"]][:1]
    assert f"Foco (equívoco ou lacuna): {belief}" in hint_call["input"]


DOUBT = speech_parts(
    "Numerador é o número de cima: ele conta quantas partes você pegou. Com suas palavras, o que o número de cima conta?",
    "relieve_load",
    "CA",
)


def test_a_clear_doubt_makes_the_ca_explain_in_a_load_relief_subobjective(tutor):
    """Dúvida clara → carga acima do limiar → address_cognitive_load: o CA explica de forma simples
    num Subobjetivo de alívio de carga, e a mensagem não vai para o juiz nem para a fala livre."""
    doubt = interpretation(message_type="Question")
    doubt["load_signals"] = doubt["load_signals"] | {"c1": {"marked": True, "quote": "não entendi"}}
    system = tutor({CallPoint.L3: doubt, CallPoint.L8: [OPENING, DOUBT]})
    objective = percept_value(system.env, "current_goal")

    system.say("não entendi, o que é numerador?")

    wait_for(lambda: len(system.tutor_lines()) == 2)
    assert not system.calls("L7") and not system.calls("L4")
    relief = percept_value(system.env, "current_goal")
    assert relief.kind == "load_relief" and relief.parent is objective
    assert relief.kolb_phase == "CA"
    call = system.calls("L8")[1]
    assert "relieve_load" in call["input"]
    assert call["prompt_version"].startswith("facilitator_ca_")
