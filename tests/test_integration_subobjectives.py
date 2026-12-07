from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_clarification import DESCRIPTION, ERROR, tracker_output
from tests.test_orchestrator_fulfilment import judgement
from tests.test_orchestrator_load_relief import RELIEF_SPEECH, strain

FREE_SPEECH = "Pense numa pizza cortada em partes iguais. O que cada parte representa?"


def overloaded_with_misconception(message_type="Answer"):
    load = {f"c{n}": {"marked": True, "quote": "não entendi"} for n in range(1, 7)}
    return tracker_output(message_type, misconceptions=True) | {"load_signals": load}


def start(tutor, *, tracker, speeches):
    system = tutor(
        {
            CallPoint.L3: tracker,
            CallPoint.L4: judgement(False),
            CallPoint.L7: {"phase": "CA"},
            CallPoint.L8: speeches,
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def called(system, call_point):
    return any(c["call_point"] == call_point for c in system.calls())


def test_overload_comes_before_clarification_when_both_apply(tutor):
    system = start(
        tutor,
        tracker=overloaded_with_misconception(),
        speeches=[speech(), speech("relieve_load", "CA", RELIEF_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    strain(system)

    system.say(f"não entendi nada: {ERROR}")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == RELIEF_SPEECH
    (relief,) = parent.children
    assert relief.kind == "load_relief"
    assert percept_value(system.env, "current_goal") is relief
    assert not called(system, "L4")


def test_a_misconception_in_a_question_is_clarified_and_not_also_routed_to_l7(tutor):
    system = start(
        tutor,
        tracker=tracker_output("Question", misconceptions=True),
        speeches=[speech(), speech("clarify", "EC", "Compare duas pizzas iguais."), speech("free", "CA", FREE_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")

    system.say(f"{ERROR}?")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    (clarification,) = parent.children
    assert clarification.kind == "clarification"
    assert DESCRIPTION in system.calls()[-1]["input"]
    assert not called(system, "L7")
    assert len(system.tutor_lines()) == 2


def test_overload_also_relieves_a_message_that_is_not_an_answer(tutor):
    system = start(
        tutor,
        tracker=overloaded_with_misconception("Request_help") | {"misconceptions": []},
        speeches=[speech(), speech("relieve_load", "CA", RELIEF_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    strain(system)

    system.say("não entendi nada, me ajuda?")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == RELIEF_SPEECH
    assert [c.kind for c in parent.children] == ["load_relief"]
    assert not called(system, "L7")


def test_a_question_without_misconception_or_overload_goes_only_to_l7(tutor):
    system = start(
        tutor,
        tracker=tracker_output("Question"),
        speeches=[speech(), speech("free", "CA", FREE_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")

    system.say("O que é denominador?")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == FREE_SPEECH
    assert parent.children == ()
    assert not called(system, "L4")
    assert sum(c["call_point"] == "L7" for c in system.calls()) == 1


def test_an_answer_is_judged_once_and_never_routed_to_l7(tutor):
    system = start(
        tutor,
        tracker=tracker_output("Answer"),
        speeches=[speech(), speech("insist", "EC", "Tente de outro ângulo.")],
    )

    system.say("3/4")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert sum(c["call_point"] == "L4" for c in system.calls()) == 1
    assert not called(system, "L7")
