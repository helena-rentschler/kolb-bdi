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


def judgement(fulfilled, quote=ANSWER):
    return {"fulfilled": fulfilled, "quote": quote if fulfilled else ""}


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
    assert l8["prompt_version"] == "facilitator_or_v1"
    assert "new_objective" in l8["input"]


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
    assert system.calls()[-1]["prompt_version"] == "facilitator_ec_v1"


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


def test_off_topic_answers_in_a_row_accumulate_and_returning_to_the_topic_resets_them(tutor):
    system = tutor(
        {
            CallPoint.L3: [OFF_TOPIC, OFF_TOPIC, interpretation()],
            CallPoint.L4: judgement(False),
            CallPoint.L8: [speech(), REORIENT, REORIENT, INSIST],
        }
    )
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)

    system.say("futebol")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.say("videogame")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)
    assert percept_value(system.env, "offtopic_counter") == 2

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 4)
    assert percept_value(system.env, "offtopic_counter") == 0
    assert percept_value(system.env, "insistance_counter") == 1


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
