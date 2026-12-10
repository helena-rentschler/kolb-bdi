"""Decomposição por lacuna: depois das tentativas, o objetivo ganha subobjetivos de reforço (L6)."""
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_fulfilment import NEXT_SPEECH, interpretation, judgement

WRONG_ANSWERS = ("Comi 3 pedaços", "Comi uns pedaços", "Comi pizza")
TRIES = [
    speech("insist", "EC", "Pense de novo na pizza. Que fração foi comida?"),
    speech("relieve_load", "CA", "O 4 diz em quantas partes a pizza foi cortada. Quantas você comeu?"),
]
REINFORCE = "Pegue uma folha e dobre em 4 partes iguais. Como você chamaria uma dessas partes?"


def start(tutor, *, judgements, speeches, phases=None):
    system = tutor({
        CallPoint.L3: interpretation(),
        CallPoint.L4: judgements,
        CallPoint.L5: [],
        CallPoint.L6: phases if phases is not None else {"phases": ["EC", "CA"]},
        CallPoint.L8: speeches,
    })
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def fulfil_all(system, message="ok"):
    """O L5 diz que a resposta cumpre todos os reforços abertos: a lacuna fecha e o pai volta."""
    current = percept_value(system.env, "current_goal")
    ids = [c.id for c in current.parent.children if c.kind == "reinforcement" and c.is_open]
    system.llm._responses[CallPoint.L5].append(
        {"fulfilled_ids": ids, "quotes": {i: message for i in ids}}
    )


def exhaust(system, first_turn=2):
    for turn, answer in enumerate(WRONG_ANSWERS, start=first_turn):
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)


def test_after_the_attempts_the_objective_is_decomposed_on_its_lacuna(tutor):
    system = start(tutor, judgements=[judgement(False)] * 3,
                   speeches=[speech(), *TRIES, speech("reinforce", "EC", REINFORCE)])
    first = percept_value(system.env, "current_goal")

    exhaust(system)

    assert first.status == "open"
    reinforcements = [c for c in first.children if c.kind == "reinforcement"]
    assert [r.kolb_phase for r in reinforcements] == ["EC", "CA"]
    current = percept_value(system.env, "current_goal")
    assert current is reinforcements[0]
    # A lacuna: os conceitos da última mensagem com menor domínio e confiança suficiente.
    assert {c.id for c in current.target_concepts} == {"c2", "c3"}
    assert current.description == "Fazer um caso pequeno e concreto com numerador e denominador e contar como fez"
    assert system.tutor_lines()[-1] == REINFORCE
    l6 = next(c for c in system.calls() if c["call_point"] == "L6")
    assert first.description in l6["input"] and "Comi pizza" in l6["input"]
    assert "Tipo de fala: reinforce" in system.calls()[-1]["input"]



def test_an_objective_already_decomposed_is_skipped_at_the_next_limit(tutor):
    system = start(
        tutor,
        judgements=[judgement(False)] * 6,
        speeches=[speech(), *TRIES, speech("reinforce", "EC", REINFORCE),
                  speech("new_objective", "EC", "Agora volte para a pizza. Que fração foi comida?"),
                  *TRIES, speech("new_objective", "OR", NEXT_SPEECH)],
    )
    first = percept_value(system.env, "current_goal")
    exhaust(system)
    fulfil_all(system)
    system.say("ok")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 5)
    assert percept_value(system.env, "current_goal") is first

    exhaust(system, first_turn=6)

    assert first.status == "skipped"
    assert percept_value(system.env, "current_goal").kolb_phase == "OR"
    assert len([c for c in first.children if c.kind == "reinforcement"]) == 2
    assert all(c.status == "fulfilled" for c in first.children)


def test_without_phases_from_the_llm_the_objective_is_skipped(tutor):
    system = start(tutor, judgements=[judgement(False)] * 3, phases=[None, None],
                   speeches=[speech(), *TRIES, speech("new_objective", "OR", NEXT_SPEECH)])
    first = percept_value(system.env, "current_goal")

    exhaust(system)

    assert first.status == "skipped"
    assert system.tutor_lines()[-1] == NEXT_SPEECH


def test_without_a_lacuna_the_tutor_asks_a_confirmation_question_once_and_then_moves_on(tutor):
    """Diagrama (c): sem conceito fraco com confiança, pergunta de confirmação na mesma fase;
    se o aluno ainda não cumpre e a lacuna segue vazia, o objetivo é pulado."""
    system = tutor({
        CallPoint.L3: interpretation() | {"concept_ids": [], "relation_ids": []},
        # O juiz cita um trecho que toca o objetivo: a resposta está no assunto mesmo sem conceito marcado.
        CallPoint.L4: [{"fulfilled": False, "quote": "pizza", "missing": ""}] * 4,
        CallPoint.L8: [speech(), *TRIES,
                       speech("confirm", "EC", "Antes de seguir: se a pizza tem 8 fatias e você come 3, o que sobra?"),
                       speech("new_objective", "OR", NEXT_SPEECH)],
    })
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    first = percept_value(system.env, "current_goal")

    for turn, answer in enumerate(("Comi 3 pedaços da pizza", "Comi uns pedaços da pizza", "Comi pizza"), start=2):
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)
    assert "Tipo de fala: confirm" in system.calls()[-1]["input"]
    assert percept_value(system.env, "current_goal") is first

    system.say("Comi pizza de novo")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 5)
    assert first.status == "skipped"
    assert not first.children
    assert system.tutor_lines()[-1] == NEXT_SPEECH


def test_the_hint_is_written_by_the_ca_facilitator(tutor):
    system = start(tutor, judgements=[judgement(False)] * 2, speeches=[speech(), *TRIES])

    for turn, answer in enumerate(WRONG_ANSWERS[:2], start=2):
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)

    hint = system.calls()[-1]
    assert "Tipo de fala: relieve_load" in hint["input"]
    assert hint["prompt_version"].startswith("facilitator_ca_")
