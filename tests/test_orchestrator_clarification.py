from cognitive_environment.constants import MASTERY_ALPHA
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_fulfilment import ANSWER, checklist, judgement

ERROR = "3/4 é maior que 1/2 porque 4 é maior que 2"
CLARIFY_SPEECH = "Imagine duas pizzas iguais, uma em 4 fatias e outra em 2. Em qual a fatia é maior?"
BACK_SPEECH = "Voltando à pizza em 4 partes: que fração foi comida?"
DESCRIPTION = "Acha que o denominador maior faz a fração maior"


def tracker_output(message_type="Answer", *, concepts=("c3",), misconceptions=()):
    return {
        "message_type": message_type,
        "concept_ids": ["c2", "c3"],
        "relation_ids": ["r1"],
        "misconceptions": [
            {
                "misconception_id": "new",
                "description": DESCRIPTION,
                "concept_ids": list(concepts),
                "relation_ids": [],
                "quote": "4 é maior que 2",
            }
        ]
        if misconceptions
        else [],
        "load_signals": checklist("c"),
        "reflection_signals": checklist("r"),
    }


def start(tutor, *, tracker, judgements=None, speeches=None):
    system = tutor(
        {
            CallPoint.L3: tracker,
            CallPoint.L4: judgements or judgement(True, "3/4"),
            CallPoint.L8: speeches or [speech(), speech("clarify", "EC", CLARIFY_SPEECH)],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def mastery(system, concept_id):
    return percept_value(system.env, "knowledge_graph").get_concept(concept_id).mastery


def test_a_relevant_misconception_creates_a_clarification_subobjective_before_judging(tutor):
    system = start(tutor, tracker=tracker_output(misconceptions=True))
    parent = percept_value(system.env, "current_goal")

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == CLARIFY_SPEECH
    (misconception,) = percept_value(system.env, "misconceptions")
    (clarification,) = parent.children
    assert clarification.kind == "clarification"
    assert clarification.misconception is misconception
    assert clarification.kolb_phase == parent.kolb_phase
    assert percept_value(system.env, "current_goal") is clarification
    assert parent.status == "open"
    assert all(c["call_point"] != "L4" for c in system.calls())
    l8 = system.calls()[-1]
    assert "clarify" in l8["input"] and DESCRIPTION in l8["input"]


def test_fulfilling_the_clarification_resolves_the_misconception_and_returns_to_the_parent(tutor):
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), tracker_output()],
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("new_objective", "EC", BACK_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    (misconception,) = percept_value(system.env, "misconceptions")
    assert mastery(system, "c3") == 0

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert system.tutor_lines()[-1] == BACK_SPEECH
    clarification = parent.children[0]
    assert clarification.status == "fulfilled"
    assert misconception.active is False
    assert mastery(system, "c3") == MASTERY_ALPHA
    assert percept_value(system.env, "current_goal") is parent
    assert parent.status == "open"


def test_skipping_the_clarification_does_not_resolve_the_misconception(tutor):
    from maspy import Belief

    system = start(
        tutor,
        tracker=tracker_output(misconceptions=True),
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("skipped", "EC", BACK_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)

    system.communicator.add(Belief("Finish_requested"))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    (misconception,) = percept_value(system.env, "misconceptions")
    assert misconception.active is True
    assert parent.children[0].status == "skipped"
    assert percept_value(system.env, "current_goal") is parent


def test_a_misconception_outside_the_current_objective_is_not_clarified(tutor):
    system = start(
        tutor,
        tracker=tracker_output(concepts=("c8",), misconceptions=True),
        speeches=[speech(), speech("new_objective", "OR", "Olhe a pizza. O que você nota?")],
    )
    first = percept_value(system.env, "current_goal")

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert first.children == ()
    assert first.status == "fulfilled"


def test_a_relevant_misconception_in_a_message_that_is_not_an_answer_is_also_clarified(tutor):
    system = start(tutor, tracker=tracker_output("Question", misconceptions=True))
    parent = percept_value(system.env, "current_goal")

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert parent.children[0].kind == "clarification"
    assert all(c["call_point"] != "L4" for c in system.calls())
