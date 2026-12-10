from cognitive_environment.constants import CONFIDENCE_GAMMA, MASTERY_ALPHA
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint
from llm.compose import build_compose_request
from tests.conftest import first_ec_objective, percept_value
from tests.test_facilitators import FIRST_OBJECTIVE, INTENT, speech, tutor  # noqa: F401 (fixture)

ANSWER = "Dividi a pizza em 4 partes iguais, comi 3 e então comi 3/4"
NEXT_SPEECH = "Olhe para a pizza dividida. O que o 3 e o 4 de 3/4 contaram nela?"


def checklist(prefix):
    return {f"{prefix}{n}": {"marked": False, "quote": ""} for n in range(1, 7)}


def interpretation(message_type="Answer"):
    return {
        "message_type": message_type,
        "concept_ids": ["c2", "c3"],
        "relation_ids": ["r1"],
        "misconceptions": [],
        "load_signals": checklist("c"),
        "reflection_signals": checklist("r"),
    }


def judgement(fulfilled, quote=ANSWER, missing=""):
    return {"fulfilled": fulfilled, "quote": quote if fulfilled else "", "missing": missing}


def concept_mastery(env, concept_id):
    return percept_value(env, "knowledge_graph").get_concept(concept_id).mastery


def start_session(tutor, *, tracker=None, judgements=None, speeches=None):
    system = tutor(
        {
            CallPoint.L3: tracker or interpretation(),
            CallPoint.L4: judgements or judgement(True),
            CallPoint.L8: speeches or [speech(), speech("new_objective", "OR", NEXT_SPEECH)],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def test_a_fulfilling_answer_raises_the_mastery_and_the_tutor_presents_the_next_objective(tutor):
    system = start_session(tutor)
    first = percept_value(system.env, "current_goal")
    system.env.incrementInsistance("test")
    system.env.incrementOfftopic("test")

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == NEXT_SPEECH
    assert first.status == "fulfilled"
    assert percept_value(system.env, "current_goal").kolb_phase == "OR"
    assert concept_mastery(system.env, "c2") == MASTERY_ALPHA
    assert concept_mastery(system.env, "c1") == 0
    (evidence,) = percept_value(system.env, "evidences")
    assert evidence.fulfills_objective is True
    assert percept_value(system.env, "insistance_counter") == 0
    assert percept_value(system.env, "offtopic_counter") == 0
    l4 = next(c for c in system.calls() if c["call_point"] == "L4")
    l8 = system.calls()[-1]
    assert l4["message_id"] == 3
    assert FIRST_OBJECTIVE in l4["input"] and ANSWER in l4["input"]
    assert l8["prompt_version"] == "facilitator_or_v7"
    assert "new_objective" in l8["input"]


def test_the_speech_after_a_fulfilled_objective_knows_what_the_student_got_right(tutor):
    """Sessão real: o juiz aceitou "20% de 50 é 10", mas a fala seguinte só abria o próximo
    objetivo; o aluno perguntou "é isso?" e nunca soube que tinha acertado."""
    system = start_session(tutor)
    first = percept_value(system.env, "current_goal")

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    l8 = system.calls()[-1]
    assert "Objetivo anterior, que o aluno acabou de cumprir: " + first.description in l8["input"]


def test_an_objective_opened_without_a_fulfilment_has_nothing_to_confirm(tutor):
    system = start_session(tutor)
    opening = next(c for c in system.calls() if c["call_point"] == "L8")
    assert "Objetivo anterior, que o aluno acabou de cumprir: nenhum" in opening["input"]


def test_the_confidence_of_the_objective_concepts_rises_with_the_fulfilment(tutor):
    system = start_session(tutor)

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    confidence = percept_value(system.env, "knowledge_graph").get_concept("c2").confidence
    # uma vez pela evidência do Tracker e outra pelo objetivo cumprido
    assert abs(confidence - (1 - (1 - CONFIDENCE_GAMMA) ** 2)) < 1e-9


def test_an_answer_that_does_not_fulfil_is_recorded_and_the_tutor_insists(tutor):
    system = start_session(
        tutor,
        judgements=judgement(False),
        speeches=[speech(), speech("insist", "EC", "Pense de novo na pizza. Que fração foi comida?")],
    )
    first = percept_value(system.env, "current_goal")

    system.say("Comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "current_goal") is first
    assert first.status == "open"
    assert concept_mastery(system.env, "c2") == 0
    (evidence,) = percept_value(system.env, "evidences")
    assert evidence.fulfills_objective is False
    assert "insist" in system.calls()[-1]["input"]


def test_a_right_but_incomplete_answer_makes_the_tutor_deepen_on_what_is_missing(tutor):
    missing = "dizer que fração da pizza foi comida"
    system = start_session(
        tutor,
        judgements=judgement(False, missing=missing),
        speeches=[speech(), speech("deepen", "EC", "Você comeu 3 pedaços. Que parte da pizza isso é?")],
    )
    first = percept_value(system.env, "current_goal")

    system.say("Comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "current_goal") is first
    assert percept_value(system.env, "insistance_counter") == 1
    l8 = system.calls()[-1]
    assert "Tipo de fala: deepen" in l8["input"]
    assert missing in l8["input"]


def test_a_message_that_is_not_an_answer_is_not_judged(tutor):
    system = start_session(tutor, tracker=interpretation("Question"))

    system.say("o que é denominador?")

    assert system.wait_for(lambda: any(c["call_point"] == "L3" for c in system.calls()))
    assert system.wait_for(lambda: len(percept_value(system.env, "evidences")) == 1)
    system.wait_for(lambda: False, timeout=0.3)
    assert [c["call_point"] for c in system.calls()].count("L4") == 0
    assert percept_value(system.env, "evidences")[0].fulfills_objective is None


def test_an_invalid_judgement_leaves_the_objective_open_and_the_orchestrator_working(tutor):
    system = start_session(tutor, judgements=[None, None, None, judgement(True)])
    first = percept_value(system.env, "current_goal")

    system.say(ANSWER)
    assert system.wait_for(lambda: any("error" in c for c in system.calls()))
    assert first.status == "open"
    assert system.orchestrator.running

    system.say(ANSWER)
    assert system.wait_for(lambda: first.status == "fulfilled")


def test_the_compose_request_carries_the_id_of_the_objective():
    request = build_compose_request("new_objective", first_ec_objective(), [])

    assert request.objective_id == first_ec_objective().id



OFF_TOPIC = interpretation() | {"concept_ids": ["c8"], "relation_ids": []}
REORIENT = speech("reorient", "EC", "Entendi. Vamos voltar à pizza: que fração foi comida?")
INSIST = speech("insist", "EC", "Pense de novo na pizza. Que fração foi comida?")


def test_an_on_topic_answer_that_does_not_fulfil_raises_only_the_insistance_counter(tutor):
    system = start_session(tutor, judgements=judgement(False), speeches=[speech(), INSIST])
    system.env.incrementOfftopic("test")

    system.say("Comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "insistance_counter") == 1
    assert percept_value(system.env, "offtopic_counter") == 0
    assert "insist" in system.calls()[-1]["input"]


def test_an_off_topic_answer_reorients_in_the_same_phase(tutor):
    system = start_session(tutor, tracker=OFF_TOPIC, judgements=judgement(False), speeches=[speech(), REORIENT])
    first = percept_value(system.env, "current_goal")

    system.say("Gosto de futebol")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 1
    assert percept_value(system.env, "insistance_counter") == 0
    assert percept_value(system.env, "current_goal") is first
    assert "reorient" in system.calls()[-1]["input"]
    assert system.calls()[-1]["prompt_version"] == "facilitator_ec_v7"


def test_a_message_with_no_target_counts_as_off_topic(tutor):
    system = start_session(
        tutor,
        tracker=OFF_TOPIC | {"concept_ids": []},
        judgements=judgement(False),
        speeches=[speech(), REORIENT],
    )

    system.say("hoje está chovendo")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 1


CONFIRM = speech("confirm", "EC", "Antes de seguir: se a pizza tem 8 fatias e você come 3, o que sobra?")


def test_the_second_off_topic_answer_without_a_lacuna_gets_a_confirmation_question(tutor):
    """Diagrama: OFFTOPIC_N mensagens fora do assunto levam à lacuna do objetivo; vazia, à
    pergunta de confirmação na mesma fase (uma vez por objetivo)."""
    system = tutor(
        {
            CallPoint.L3: [OFF_TOPIC, OFF_TOPIC, OFF_TOPIC, interpretation()],
            CallPoint.L4: judgement(False),
            CallPoint.L8: [speech(), REORIENT, CONFIRM, REORIENT, INSIST],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    first = percept_value(system.env, "current_goal")

    system.say("futebol")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 1
    system.say("videogame")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert "Tipo de fala: confirm" in system.calls()[-1]["input"]
    assert percept_value(system.env, "current_goal") is first
    assert percept_value(system.env, "offtopic_counter") == 0

    system.say("cinema")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 4)
    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 5)
    assert percept_value(system.env, "offtopic_counter") == 0
    assert percept_value(system.env, "insistance_counter") == 1
    assert not first.children


NEXT_PHASE = speech("new_objective", "OR", NEXT_SPEECH)
REORIENT_AGAIN = speech("reorient", "EC", "Pense num bolo cortado em 6 pedaços iguais: como contaria quanto sobrou depois de comer 2?")


def test_off_topic_answers_after_the_confirmation_skip_the_objective(tutor):
    """Diagrama: fora do assunto de novo, sem como decompor (já confirmado), o objetivo é pulado."""
    system = tutor(
        {
            CallPoint.L3: OFF_TOPIC,
            CallPoint.L4: judgement(False),
            CallPoint.L8: [speech(), REORIENT, CONFIRM, REORIENT_AGAIN, NEXT_PHASE],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    first = percept_value(system.env, "current_goal")

    for lines, message in enumerate(("futebol", "videogame", "cinema", "praia"), start=2):
        system.say(message)
        assert system.wait_for(lambda: len(system.tutor_lines()) == lines)

    assert first.status == "skipped"
    assert percept_value(system.env, "current_goal") is not first
    assert not first.children
    assert system.tutor_lines()[-1] == NEXT_SPEECH


def test_the_second_off_topic_answer_with_a_lacuna_decomposes_the_objective(tutor):
    system = tutor(
        {
            CallPoint.L3: [OFF_TOPIC, OFF_TOPIC],
            CallPoint.L4: judgement(False),
            CallPoint.L6: {"phases": ["EC"]},
            CallPoint.L8: [speech(), REORIENT, speech("reinforce", "EC", "Dobre uma folha em 4 partes iguais. Como chamaria uma delas?")],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    first = percept_value(system.env, "current_goal")
    for target in first.targets:
        target.confidence, target.mastery = 1.0, 0.1

    system.say("futebol")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.say("videogame")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)

    (reinforcement,) = first.children
    assert reinforcement.kind == "reinforcement"
    assert percept_value(system.env, "current_goal") is reinforcement
    assert "Tipo de fala: reinforce" in system.calls()[-1]["input"]


def test_both_counters_reset_when_the_objective_changes(tutor):
    system = start_session(tutor, judgements=[judgement(False), judgement(True)],
                           speeches=[speech(), INSIST, speech("new_objective", "OR", NEXT_SPEECH)])

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: percept_value(system.env, "insistance_counter") == 1)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.env.incrementOfftopic("test")

    system.say(ANSWER)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert percept_value(system.env, "insistance_counter") == 0
    assert percept_value(system.env, "offtopic_counter") == 0


def test_after_the_attempt_limit_the_tutor_moves_on_to_the_next_phase(tutor):
    other_angles = [
        speech("insist", "EC", "Pense de novo na pizza. Que fração foi comida?"),
        speech("relieve_load", "CA", "Uma pista: o 4 diz em quantas partes iguais a pizza foi cortada. Quantas você comeu?"),
    ]
    system = start_session(
        tutor,
        judgements=judgement(False),
        speeches=[speech(), *other_angles, speech("new_objective", "OR", NEXT_SPEECH)],
    )
    first = percept_value(system.env, "current_goal")

    for turn, answer in enumerate(("Comi 3 pedaços", "Comi uns pedaços", "Comi pizza"), start=2):
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)

    assert first.status == "skipped"
    assert percept_value(system.env, "current_goal").kolb_phase == "OR"
    assert system.tutor_lines()[-1] == NEXT_SPEECH


def test_a_missing_part_makes_the_tutor_deepen_even_when_the_message_has_no_target(tutor):
    system = start_session(
        tutor,
        tracker=OFF_TOPIC,
        judgements=judgement(False, missing="dizer que fração foi comida"),
        speeches=[speech(), speech("deepen", "EC", "Você comeu 3 pedaços. Que parte da pizza isso é?")],
    )

    system.say("contei os pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert "Tipo de fala: deepen" in system.calls()[-1]["input"]
    assert percept_value(system.env, "offtopic_counter") == 0


def test_a_message_the_tracker_cannot_interpret_is_still_judged_and_answered(tutor):
    """Sessão real: o L3 falhou duas vezes e o tutor ficou mudo, com o aluno esperando."""
    system = start_session(tutor, tracker=[None, None])

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert system.tutor_lines()[-1] == NEXT_SPEECH
    assert any(c["call_point"] == "L4" for c in system.calls())


def test_an_answer_the_judge_quotes_is_on_topic_even_without_tagged_concepts(tutor):
    """Sessão real: "20% de 50 nao eh 20?" virou "fora do assunto" porque o L3 não marcou conceito,
    embora o juiz tenha citado esse trecho como o mais próximo do objetivo."""
    system = start_session(
        tutor,
        tracker=OFF_TOPIC | {"concept_ids": []},
        judgements={"fulfilled": False, "quote": "Comi 3 pedaços", "missing": ""},
        speeches=[speech(), INSIST],
    )

    system.say("Comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 0
    assert "insist" in system.calls()[-1]["input"]


def test_a_quote_that_shares_nothing_with_the_objective_does_not_keep_the_answer_on_topic(tutor):
    """Roteiro de 10/12: o juiz citou "qual o melhor time de futebol?" inteiro como trecho mais
    próximo do objetivo, e o tutor insistiu e deu pista em vez de reorientar."""
    system = start_session(
        tutor,
        tracker=OFF_TOPIC | {"concept_ids": []},
        judgements={"fulfilled": False, "quote": "qual o melhor time de futebol?", "missing": ""},
        speeches=[speech(), REORIENT],
    )

    system.say("qual o melhor time de futebol?")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 1
    assert "reorient" in system.calls()[-1]["input"]


def test_when_the_judge_fails_the_tutor_still_answers_by_insisting(tutor):
    """Sessão real: o juiz quebrou (prompt inválido) e o aluno ficou sem resposta."""
    system = start_session(tutor, judgements=[None, None], speeches=[speech(), INSIST])

    system.say(ANSWER)

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert "insist" in system.calls()[-1]["input"]


def test_a_missing_part_that_only_restates_the_objective_is_not_a_missing_part(tutor):
    """Sessão 4: o juiz pôs o objetivo inteiro em `missing` e o tutor "aprofundou" repetindo tudo."""
    system = start_session(
        tutor,
        judgements=judgement(False, missing=FIRST_OBJECTIVE),
        speeches=[speech(), INSIST],
    )

    system.say("Comi 3 pedaços")

    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert "insist" in system.calls()[-1]["input"]



def test_the_second_answer_without_fulfilment_gets_a_hint_instead_of_another_question(tutor):
    """Sessão 5: dez turnos de "imagine…" sem nenhuma pista; o aluno nunca ouviu a palavra vapor."""
    system = start_session(
        tutor,
        judgements=judgement(False),
        speeches=[speech(), INSIST, speech("relieve_load", "CA", "Uma pista: conte as fatias. Quantas sobraram?")],
    )

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert "Tipo de fala: insist" in system.calls()[-1]["input"]

    system.say("Comi uns pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert "Tipo de fala: relieve_load" in system.calls()[-1]["input"]


def test_an_off_topic_answer_is_counted_and_returning_to_the_topic_resets_the_count(tutor):
    system = tutor(
        {
            CallPoint.L3: [OFF_TOPIC, interpretation()],
            CallPoint.L4: judgement(False),
            CallPoint.L8: [speech(), REORIENT, INSIST],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)

    system.say("futebol")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert percept_value(system.env, "offtopic_counter") == 1

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert percept_value(system.env, "offtopic_counter") == 0
    assert percept_value(system.env, "insistance_counter") == 1
