import time

import pytest

from cognitive_environment.constants import COGNITIVE_LOAD_LIMIAR, DOUBT_LOAD
from maspy import Admin, Belief

from agents.Communicator import Communicator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import CognitiveEnvironment
from cognitive_environment.Message import MessageType
from cognitive_environment.constants import BEHAVIOR_WINDOW, CONFIDENCE_GAMMA, LOAD_ALPHA, MASTERY_BETA
from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint
from tests.conftest import percept_value

INTENT = "quero aprender frações"
SUM = "Somei 1/2 com 1/3 e deu 2/5, porque somei os de cima e os de baixo."


def item(marked=False, quote=""):
    return {"marked": marked, "quote": quote}


def checklist(prefix):
    return {f"{prefix}{n}": item() for n in range(1, 7)}


def interpretation(misconceptions=(), **changes):
    return {
        "message_type": "Answer",
        "concept_ids": ["c8"],
        "relation_ids": [],
        "misconceptions": list(misconceptions),
        "load_signals": checklist("c"),
        "reflection_signals": checklist("r"),
    } | changes


def hit(misconception_id, quote, description="Soma numeradores e denominadores"):
    return {
        "misconception_id": misconception_id,
        "description": description,
        "concept_ids": ["c8"],
        "relation_ids": [],
        "quote": quote,
    }


@pytest.fixture
def session(env, tmp_path):
    admin = Admin()
    agents = []

    def start(responses):
        llm = FakeLLM(responses, log_path=tmp_path / "calls.jsonl")
        tracker = Tracker(llm=llm)
        communicator = Communicator()
        agents.extend([tracker, communicator])
        admin.connect_to([tracker, communicator], env)
        admin.start_event.set()
        admin.start_agents(agents)
        return communicator, tracker

    yield start

    admin.stop_agents(agents)
    admin.reset_instance()


def wait_for(condition, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError("A condição não foi atingida a tempo.")


def say(env, communicator, text, expected_messages):
    communicator.add(Belief("Message_received", text))
    wait_for(lambda: len(percept_value(env, "messages")) >= expected_messages)


def start_session(env, session, responses):
    communicator, tracker = session(responses)
    say(env, communicator, INTENT, 1)
    wait_for(lambda: percept_value(env, "knowledge_graph").concepts)
    return communicator


def concept(env, concept_id):
    return percept_value(env, "knowledge_graph").get_concept(concept_id)


def set_mastery(env, concept_id, mastery):
    percept_value(env, "knowledge_graph").update(concept(env, concept_id), mastery=mastery)


def test_the_learning_intent_is_not_interpreted_but_the_next_messages_are(env, session):
    communicator = start_session(env, session, {CallPoint.L3: interpretation()})
    assert percept_value(env, "evidences") == []

    say(env, communicator, "Somei 1/2 com 1/2 e deu 1.", 2)
    wait_for(lambda: percept_value(env, "evidences"))

    (evidence,) = percept_value(env, "evidences")
    assert evidence.message.id == 2
    assert evidence.type == MessageType.ANSWER
    assert [c.id for c in evidence.target_concepts] == ["c8"]
    assert percept_value(env, "misconceptions") == []


def test_a_message_without_misconception_raises_confidence_and_keeps_mastery(env, session):
    communicator = start_session(env, session, {CallPoint.L3: interpretation()})
    set_mastery(env, "c8", 0.5)

    say(env, communicator, "Somei 1/2 com 1/2 e deu 1.", 2)
    wait_for(lambda: percept_value(env, "evidences"))

    assert concept(env, "c8").confidence == pytest.approx(CONFIDENCE_GAMMA)
    assert concept(env, "c8").mastery == pytest.approx(0.5)
    assert concept(env, "c7").confidence == 0


def test_a_new_misconception_is_created_and_lowers_mastery(env, session):
    communicator = start_session(
        env, session, {CallPoint.L3: interpretation([hit("new", "somei os de cima e os de baixo")])}
    )
    set_mastery(env, "c8", 0.5)

    say(env, communicator, SUM, 2)
    wait_for(lambda: percept_value(env, "misconceptions"))

    (misconception,) = percept_value(env, "misconceptions")
    assert misconception.description == "Soma numeradores e denominadores"
    assert [m.id for m in misconception.messages] == [2]
    assert misconception.active
    assert concept(env, "c8").mastery == pytest.approx(0.5 - MASTERY_BETA * 0.5)
    assert len(percept_value(env, "evidences")) == 1


@pytest.mark.parametrize("message_type", ["Request_example", "Request_help"])
def test_a_request_does_not_create_a_misconception(env, session, message_type):
    """Sessão real: "pode explicar com um exemplo? tipo 10% de 100" virou equívoco e o tutor
    respondeu duas vezes (esclarecimento + resposta livre), ficando um turno atrasado."""
    communicator = start_session(env, session, {CallPoint.L3: interpretation(
        [hit("new", "10% de 100", description="O aluno não consegue aplicar porcentagem")],
        message_type=message_type,
    )})

    say(env, communicator, "pode explicar com um exemplo? tipo 10% de 100", 2)
    wait_for(lambda: percept_value(env, "evidences"))
    time.sleep(0.3)

    assert percept_value(env, "misconceptions") == []


def test_an_active_misconception_that_reappears_gets_the_new_message(env, session):
    responses = [
        interpretation([hit("new", "somei os de cima e os de baixo")]),
        interpretation([hit("m1", "somei os numeradores")], concept_ids=[]),
    ]
    communicator = start_session(env, session, {CallPoint.L3: responses})
    set_mastery(env, "c8", 0.5)

    say(env, communicator, SUM, 2)
    wait_for(lambda: percept_value(env, "misconceptions"))
    mastery_after_first = concept(env, "c8").mastery
    say(env, communicator, "Então somei os numeradores de novo: 1/4 + 1/4 = 2/8.", 3)
    wait_for(lambda: len(percept_value(env, "misconceptions")[0].messages) == 2)

    (misconception,) = percept_value(env, "misconceptions")
    assert [m.id for m in misconception.messages] == [2, 3]
    assert len(percept_value(env, "evidences")) == 2
    assert concept(env, "c8").mastery == pytest.approx(mastery_after_first * (1 - MASTERY_BETA))


def test_confidence_never_goes_down(env, session):
    responses = [interpretation(), interpretation(concept_ids=[], relation_ids=[])]
    communicator = start_session(env, session, {CallPoint.L3: responses})

    say(env, communicator, "Somei 1/2 com 1/2 e deu 1.", 2)
    wait_for(lambda: len(percept_value(env, "evidences")) == 1)
    after_first = concept(env, "c8").confidence
    say(env, communicator, "Não sei.", 3)
    wait_for(lambda: len(percept_value(env, "evidences")) == 2)

    assert concept(env, "c8").confidence == after_first


def test_an_invalid_interpretation_records_a_bare_answer_and_nothing_else(env, session):
    """Sem interpretação, a mensagem vira resposta sem conceitos, para o juiz avaliar e o tutor responder."""
    communicator = start_session(env, session, {CallPoint.L3: "isto não é JSON"})

    say(env, communicator, "Somei 1/2 com 1/2 e deu 1.", 2)
    wait_for(lambda: percept_value(env, "evidences"))

    (evidence,) = percept_value(env, "evidences")
    assert evidence.type == MessageType.ANSWER
    assert not evidence.target_concepts and not evidence.target_relations
    assert percept_value(env, "misconceptions") == []


def profile_after(env, attribute, profile="cognitive_profile"):
    return getattr(percept_value(env, profile), attribute)


def test_text_load_alone_is_the_share_of_marked_items_weighted_by_alpha(env, session):
    load = checklist("c") | {"c2": item(True, "desisto"), "c6": item(True, "e as")}
    communicator = start_session(
        env, session, {CallPoint.L3: interpretation(load_signals=load)}
    )

    say(env, communicator, "Ah, desisto, e as frações...", 2)
    wait_for(lambda: profile_after(env, "cognitive_load") > 0)

    assert profile_after(env, "cognitive_load") == pytest.approx(LOAD_ALPHA * 2 / 6)


def test_a_clear_doubt_raises_the_load_above_the_limiar(env, session):
    """Dúvida clara ("não entendi", "o que é...?"): o CA precisa explicar logo, então a carga
    vai a DOUBT_LOAD mesmo com um único item marcado."""
    load = checklist("c") | {"c1": item(True, "não entendi")}
    communicator = start_session(
        env, session, {CallPoint.L3: interpretation(load_signals=load)}
    )

    say(env, communicator, "Não entendi o que é isso de fração.", 2)
    wait_for(lambda: profile_after(env, "cognitive_load") > 0)

    assert profile_after(env, "cognitive_load") == pytest.approx(DOUBT_LOAD)
    assert DOUBT_LOAD >= COGNITIVE_LOAD_LIMIAR


def test_behavior_load_alone_comes_from_counters_and_help_requests(env, session):
    communicator = start_session(
        env, session, {CallPoint.L3: interpretation(message_type="Request_help")}
    )
    env.incrementInsistance("Orchestrator")
    env.incrementInsistance("Orchestrator")

    say(env, communicator, "Me ajuda com essa soma de frações?", 2)
    wait_for(lambda: profile_after(env, "cognitive_load") > 0)

    behavior = (1 + 0 + 1 / BEHAVIOR_WINDOW + 0 + 0) / 5
    assert profile_after(env, "cognitive_load") == pytest.approx((1 - LOAD_ALPHA) * behavior)


def test_text_and_behavior_loads_are_combined(env, session):
    load = checklist("c") | {"c3": item(True, "me ajuda")}
    responses = [
        interpretation([hit("new", "somei os de cima e os de baixo")]),
        interpretation([hit("m1", "somei os numeradores")], load_signals=load),
    ]
    communicator = start_session(env, session, {CallPoint.L3: responses})
    say(env, communicator, SUM, 2)
    wait_for(lambda: percept_value(env, "misconceptions"))
    env.incrementOfftopic("Orchestrator")
    env.incrementOfftopic("Orchestrator")

    say(env, communicator, "Somei os numeradores de novo, me ajuda.", 3)
    wait_for(lambda: len(percept_value(env, "evidences")) == 2)
    wait_for(lambda: profile_after(env, "cognitive_load") > 0.2)

    behavior = (0 + 1 + 0 + 0 + 1) / 5
    expected = LOAD_ALPHA * 1 / 6 + (1 - LOAD_ALPHA) * behavior
    assert profile_after(env, "cognitive_load") == pytest.approx(expected)


def test_reflection_depth_is_the_running_average_of_the_messages(env, session):
    first = checklist("r") | {"r1": item(True, "somei"), "r2": item(True, "porque")}
    second = {f"r{n}": item(True, "somei") for n in range(1, 5)} | {"r5": item(), "r6": item()}
    responses = [
        interpretation(reflection_signals=first),
        interpretation(reflection_signals=second),
    ]
    communicator = start_session(env, session, {CallPoint.L3: responses})

    say(env, communicator, "Somei os dois porque são frações.", 2)
    wait_for(lambda: profile_after(env, "reflection_depth_avg", "metacognitive_profile") > 0)
    assert profile_after(env, "reflection_depth_avg", "metacognitive_profile") == pytest.approx(2 / 6)

    say(env, communicator, "Somei de novo, somei mais uma vez.", 3)
    wait_for(lambda: profile_after(env, "reflection_depth_avg", "metacognitive_profile") > 0.4)
    assert profile_after(env, "reflection_depth_avg", "metacognitive_profile") == pytest.approx(
        (2 / 6 + 4 / 6) / 2
    )


def test_an_invalid_interpretation_leaves_the_profiles_untouched(env, session):
    communicator = start_session(env, session, {CallPoint.L3: "isto não é JSON"})

    say(env, communicator, "Não entendi nada.", 2)
    time.sleep(0.5)

    assert profile_after(env, "cognitive_load") == 0
    assert profile_after(env, "reflection_depth_avg", "metacognitive_profile") == 0
