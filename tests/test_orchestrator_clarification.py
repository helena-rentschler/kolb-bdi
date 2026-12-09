from cognitive_environment.constants import MASTERY_ALPHA
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_fulfilment import ANSWER, checklist, judgement

ERROR = "3/4 é maior que 1/2 porque 4 é maior que 2"
CLARIFY_SPEECH = "Imagine duas pizzas iguais, uma em 4 fatias e outra em 2. Em qual a fatia é maior?"
BACK_SPEECH = "Voltando à pizza em 4 partes: que fração foi comida?"
NEXT_PHASE = "Olhe as duas pizzas que você dividiu. O que você percebe sobre o tamanho das fatias?"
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


def start(tutor, *, tracker, judgements=None, speeches=None, free_phase=None):
    system = tutor(
        ({CallPoint.L7: {"phase": free_phase}} if free_phase else {}) | {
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
        # A mesma resposta é julgada no esclarecimento (cumpre) e no objetivo de origem (não cumpre).
        judgements=[judgement(True, "3/4"), judgement(False)],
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


def test_a_request_for_an_example_gets_one_free_reply_and_no_clarification(tutor):
    """Sessão real: "pode explicar com um exemplo?" virou equívoco e saíram duas falas,
    esclarecimento e resposta livre. Um pedido não afirma nada: só a resposta livre (L7).
    Uma pergunta com ideia errada é esclarecida (tests/test_integration_subobjectives.py)."""
    free = "Pense em duas pizzas iguais. O que muda quando a cortamos em mais partes?"
    system = start(
        tutor,
        tracker=tracker_output("Request_example", misconceptions=True),
        speeches=[speech(), speech("free", "OR", free), speech("clarify", "EC", CLARIFY_SPEECH)],
        free_phase="OR",
    )
    parent = percept_value(system.env, "current_goal")

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert not system.wait_for(lambda: len(system.tutor_lines()) > 2, timeout=1)
    assert system.tutor_lines()[-1] == free
    assert not parent.children
    assert not percept_value(system.env, "misconceptions")
    assert all(c["call_point"] != "L4" for c in system.calls())


def test_a_new_misconception_during_a_clarification_is_judged_not_nested(tutor):
    """Sessão real: o21, o22 e o23 (este dentro do o22), um esclarecimento por mensagem."""
    other = {
        "misconception_id": "new", "description": "acha que 15% de 80 é 15",
        "concept_ids": ["c3"], "relation_ids": [], "quote": "4 é maior que 2",
    }
    second = tracker_output(misconceptions=True) | {"misconceptions": [other]}
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), second],
        judgements=judgement(False, ""),
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("insist", "EC", BACK_SPEECH)],
    )
    parent = percept_value(system.env, "current_goal")
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    clarification = parent.children[0]

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert not clarification.children
    assert percept_value(system.env, "current_goal") is clarification
    assert any(c["call_point"] == "L4" for c in system.calls())


def test_the_clarification_is_judged_on_replacing_the_wrong_idea_not_on_restating_it(tutor):
    """Sessão real: o juiz recebia "deve mostrar: Esclarecer: acha que 20% de 50 é 20", recusou
    "20% de 50 é 10" (certo) e aceitou "eu não falei isso"."""
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), tracker_output()],
        # A mesma resposta é julgada no esclarecimento (cumpre) e no objetivo de origem (não cumpre).
        judgements=[judgement(True, "3/4"), judgement(False)],
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("new_objective", "EC", BACK_SPEECH)],
    )
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    l4 = next(c for c in system.calls() if c["call_point"] == "L4")
    assert "ideia certa no lugar desta ideia errada: " + DESCRIPTION in l4["input"]
    assert "Esclarecer:" not in l4["input"]


def test_after_a_clarification_the_speech_confirms_the_corrected_idea_not_the_wrong_one(tutor):
    """Sessão 4: depois do esclarecimento, $acertou trazia o equívoco e o "Certo" confirmou outra coisa."""
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), tracker_output()],
        # A mesma resposta é julgada no esclarecimento (cumpre) e no objetivo de origem (não cumpre).
        judgements=[judgement(True, "3/4"), judgement(False)],
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("new_objective", "EC", BACK_SPEECH)],
    )
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    l8 = system.calls()[-1]
    assert "acabou de cumprir: trocou por uma ideia certa a ideia errada de que " + DESCRIPTION in l8["input"]


def test_an_answer_that_also_fulfils_the_origin_closes_both_and_moves_on(tutor):
    """Sessão de 08/12: a resposta que cumpriu o desvio já respondia o objetivo de origem, e o
    tutor repetia a pergunta dele. Agora o L4 julga a mesma resposta na origem."""
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), tracker_output()],
        judgements=[judgement(True, "3/4"), judgement(True, "3/4")],
        speeches=[speech(), speech("clarify", "EC", CLARIFY_SPEECH), speech("new_objective", "OR", NEXT_PHASE)],
    )
    parent = percept_value(system.env, "current_goal")
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    (clarification,) = parent.children

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert clarification.status == "fulfilled"
    assert parent.status == "fulfilled"
    assert percept_value(system.env, "current_goal").kolb_phase == "OR"
    assert system.tutor_lines()[-1] == NEXT_PHASE
    l4 = [c for c in system.calls() if c["call_point"] == "L4"]
    assert len(l4) == 2 and parent.description in l4[1]["input"]


def test_a_skipped_clarification_does_not_reopen_for_the_same_misconception(tutor):
    """Sessão Haiku 2026-12-09: o esclarecimento pulado reabria na hora (o16 → o17), e o aluno
    nunca chegava à decomposição. Pulado o esclarecimento, a resposta vai ao juiz do objetivo."""
    from maspy import Belief

    again = tracker_output(misconceptions=True)
    again["misconceptions"][0]["misconception_id"] = "m1"
    system = start(
        tutor,
        tracker=[tracker_output(misconceptions=True), again],
        judgements=judgement(False),
        speeches=[
            speech(),
            speech("clarify", "EC", CLARIFY_SPEECH),
            speech("skipped", "EC", BACK_SPEECH),
            speech("insist", "EC", "Pense em duas barras iguais: uma cortada em 4 e outra em 2. Onde o pedaço é maior?"),
        ],
    )
    parent = percept_value(system.env, "current_goal")
    system.say(ERROR)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.communicator.add(Belief("Finish_requested"))
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)

    system.say(ERROR)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 4)
    assert len(parent.children) == 1
    assert percept_value(system.env, "current_goal") is parent
    assert any(c["call_point"] == "L4" for c in system.calls())
    assert "insist" in system.calls()[-1]["input"]
