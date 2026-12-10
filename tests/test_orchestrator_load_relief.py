from maspy import Belief

from cognitive_environment.constants import COGNITIVE_LOAD_LIMIAR
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_fulfilment import ANSWER, checklist, interpretation, judgement

RELIEF_SPEECH = "Vamos por partes: uma pizza em 4 fatias iguais. Quantas fatias você comeu?"
BACK_SPEECH = "Voltando à pizza: que fração foi comida?"


def overloaded(message_type="Answer"):
    """Todos os sinais de carga do texto marcados: com os contadores altos, passa do limiar."""
    load = {f"c{n}": {"marked": True, "quote": "não entendi"} for n in range(1, 7)}
    return interpretation(message_type) | {"load_signals": load}


def calm():
    return interpretation() | {"load_signals": checklist("c")}


def start(tutor, *, tracker, judgements=None, speeches=None):
    system = tutor(
        {
            CallPoint.L3: tracker,
            CallPoint.L4: judgements or judgement(True, "Comi 3 fatias de 4"),
            CallPoint.L8: speeches or [speech(), speech("relieve_load", "CA", RELIEF_SPEECH)],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def strain(system):
    system.env.incrementInsistance("test")
    system.env.incrementInsistance("test")
    system.env.incrementOfftopic("test")


def test_a_load_above_the_limit_creates_a_ca_relief_subobjective_under_the_current_objective(tutor):
    system = start(tutor, tracker=overloaded())
    parent = percept_value(system.env, "current_goal")
    strain(system)

    system.say("não entendi nada, comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == RELIEF_SPEECH
    assert percept_value(system.env, "cognitive_profile").cognitive_load > COGNITIVE_LOAD_LIMIAR
    (relief,) = parent.children
    assert relief.kind == "load_relief"
    assert relief.kolb_phase == "CA"
    assert relief.targets == parent.targets
    assert percept_value(system.env, "current_goal") is relief
    assert parent.status == "open"
    assert all(c["call_point"] != "L4" for c in system.calls())
    l8 = system.calls()[-1]
    assert l8["prompt_version"] == "facilitator_ca_v7"
    assert "relieve_load" in l8["input"]


def test_a_load_below_the_limit_follows_the_normal_flow(tutor):
    system = start(
        tutor,
        tracker=calm(),
        judgements=judgement(True),
        speeches=[speech(), speech("new_objective", "OR", "Olhe a pizza. O que o 3 e o 4 contaram?")],
    )
    first = percept_value(system.env, "current_goal")
    strain(system)

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert first.children == ()
    assert first.status == "fulfilled"
    assert any(c["call_point"] == "L4" for c in system.calls())


def test_fulfilling_the_relief_subobjective_returns_to_the_parent_objective(tutor):
    system = start(
        tutor,
        tracker=[overloaded(), calm()],
        # A resposta cumpre o alívio e é julgada também na origem, que ela não cumpre.
        judgements=[judgement(True, "Comi 3 fatias de 4"), judgement(False)],
        speeches=[speech(), speech("relieve_load", "CA", RELIEF_SPEECH), speech("new_objective", "EC", BACK_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    strain(system)
    system.say("não entendi nada")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)

    system.say("Comi 3 fatias de 4")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert system.tutor_lines()[-1] == BACK_SPEECH
    assert parent.children[0].status == "fulfilled"
    assert percept_value(system.env, "current_goal") is parent
    assert parent.status == "open"


def test_skipping_the_relief_subobjective_returns_to_the_parent_objective(tutor):
    system = start(
        tutor,
        tracker=overloaded(),
        speeches=[speech(), speech("relieve_load", "CA", RELIEF_SPEECH), speech("skipped", "EC", BACK_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    strain(system)
    system.say("não entendi nada")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)

    system.communicator.add(Belief("Finish_requested"))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert parent.children[0].status == "skipped"
    assert percept_value(system.env, "current_goal") is parent
    assert parent.status == "open"


def test_a_high_load_inside_the_relief_does_not_create_another_one(tutor):
    system = start(
        tutor,
        tracker=overloaded(),
        judgements=judgement(False),
        speeches=[speech(), speech("relieve_load", "CA", RELIEF_SPEECH), speech("insist", "CA", "Mais um passo: qual é o 4?")],
    )
    parent = percept_value(system.env, "current_goal")
    strain(system)
    system.say("não entendi nada")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    relief = percept_value(system.env, "current_goal")

    # A dúvida clara já põe a carga acima do limiar (DOUBT_LOAD), sem forçar os contadores.
    system.say("continuo sem entender, não entendi")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert parent.children == (relief,)
    assert relief.children == ()
    assert percept_value(system.env, "current_goal") is relief
    assert "insist" in system.calls()[-1]["input"]


def test_without_room_for_a_relief_subobjective_the_answer_is_judged_normally(tutor):
    system = start(
        tutor,
        tracker=overloaded(),
        judgements=judgement(False),
        speeches=[speech(), speech("insist", "EC", "Pense de novo na pizza. Que fração foi comida?")],
    )
    parent = percept_value(system.env, "current_goal")
    for phase in ("EC", "OR", "CA", "EA"):
        parent.add_subobjective(
            "passo", phase, target_concepts=parent.target_concepts, target_relations=[]
        )

    system.say("não entendi nada")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert all(child.kind == "normal" for child in parent.children)
    assert any(c["call_point"] == "L4" for c in system.calls())
    assert percept_value(system.env, "current_goal") is parent


def test_the_environment_flags_the_overload_only_above_the_limit(env):
    assert percept_value(env, "cognitive_overload") is False

    env.updateCognitiveProfile("Tracker", cognitive_load=COGNITIVE_LOAD_LIMIAR)
    assert percept_value(env, "cognitive_overload") is False

    env.updateCognitiveProfile("Tracker", cognitive_load=COGNITIVE_LOAD_LIMIAR + 0.01)
    assert percept_value(env, "cognitive_overload") is True
