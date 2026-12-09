import shutil

from cognitive_environment.constants import MAX_DEPTH
from llm.LLMClient import CallPoint
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_fulfilment import INSIST, OFF_TOPIC, REORIENT, interpretation, judgement
from llm.prompts import PROMPTS_DIR

REINFORCE = speech("reinforce", "EC", "Volte à pizza inteira. Em quantas partes ela foi dividida?")
CONFIRM = speech("confirm", "EC", "Em uma pizza dividida em 4, o que o 4 conta?")
HINT = speech("relieve_load", "CA", "O 4 diz em quantas partes iguais a pizza foi cortada. Quantas você comeu?")
STALLED = ("Comi 3 pedaços", "Comi uns pedaços", "Comi 3 pedaços de novo")


def stall(system, answers=STALLED):
    """No assunto, sem cumprir: insistir, pista do CA e, no teto de tentativas, a lacuna decide."""
    for turn, answer in enumerate(answers, start=2):
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)


def start_session(tutor, tmp_path, *, tracker, speeches, phases=("EC", "CA")):
    prompts = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, prompts)
    (prompts / "lacuna_phases_v1.md").write_text(
        "Lacuna:\n$lacuna\nMensagem: $mensagem\n", encoding="utf-8"
    )
    system = tutor(
        {
            CallPoint.L3: tracker,
            CallPoint.L4: judgement(False),
            CallPoint.L6: {"phases": list(phases)} if phases else None,
            CallPoint.L8: [speech(), *speeches],
        }
    )
    system.llm.prompts_dir = prompts
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    return system


def know(system, concept_id, *, mastery, confidence):
    graph = percept_value(system.env, "knowledge_graph")
    graph.update(graph.get_concept(concept_id), mastery=mastery, confidence=confidence)


def know_relation(system, relation_id, *, mastery, confidence):
    graph = percept_value(system.env, "knowledge_graph")
    graph.update(graph.get_relation(relation_id), mastery=mastery, confidence=confidence)


def l6_calls(system):
    return [c for c in system.calls() if c["call_point"] == "L6"]


def test_three_stalled_answers_decompose_by_the_gap_of_the_last_message(tutor, tmp_path):
    system = start_session(tutor, tmp_path, tracker=interpretation(), speeches=[INSIST, HINT, REINFORCE])
    first = percept_value(system.env, "current_goal")
    know(system, "c2", mastery=0.1, confidence=0.9)
    know(system, "c3", mastery=0.5, confidence=0.9)
    # Três evidências dão confiança à relação r1: dominada, ela fica fora da lacuna.
    know_relation(system, "r1", mastery=0.9, confidence=0.9)

    stall(system, STALLED[:2])
    assert l6_calls(system) == []
    assert percept_value(system.env, "insistance_counter") == 2
    system.say(STALLED[2])
    assert system.wait_for(lambda: len(system.tutor_lines()) == 4)

    assert [c.kolb_phase for c in first.children] == ["EC", "CA"]
    assert all(c.kind == "reinforcement" and c.depth == first.depth + 1 for c in first.children)
    assert [t.id for t in first.children[0].target_concepts] == ["c2"]
    assert first.children[0].target_relations == ()
    assert percept_value(system.env, "current_goal") is first.children[0]
    assert percept_value(system.env, "insistance_counter") == 0
    (l6,) = l6_calls(system)
    assert "- numerador" in l6["input"] and "- denominador" not in l6["input"]
    assert "Comi 3 pedaços de novo" in l6["input"]
    last = system.calls()[-1]
    assert last["prompt_version"] == "facilitator_ec_v7"
    assert "reinforce" in last["input"]


def test_two_off_topic_answers_decompose_by_the_gap_of_the_current_objective(tutor, tmp_path):
    system = start_session(
        tutor, tmp_path, tracker=OFF_TOPIC, speeches=[REORIENT, REINFORCE], phases=("EC",)
    )
    first = percept_value(system.env, "current_goal")
    know(system, "c2", mastery=0.6, confidence=0.7)
    know(system, "c3", mastery=0.2, confidence=0.7)

    system.say("futebol")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    assert l6_calls(system) == []
    system.say("videogame")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)

    (child,) = first.children
    assert [t.id for t in child.target_concepts] == ["c3"]
    assert percept_value(system.env, "current_goal") is child
    assert percept_value(system.env, "offtopic_counter") == 0
    assert "reinforce" in system.calls()[-1]["input"]


def test_an_empty_gap_asks_a_confirmation_question_in_the_same_phase_without_decomposing(tutor, tmp_path):
    system = start_session(tutor, tmp_path, tracker=interpretation(), speeches=[INSIST, HINT, CONFIRM])
    first = percept_value(system.env, "current_goal")
    # Cada evidência sobe a confiança de c2, c3 e r1 (γ): baixa a confiança depois de cada uma.
    for turn, answer in enumerate(STALLED, start=2):
        know(system, "c2", mastery=0.1, confidence=0.1)
        know(system, "c3", mastery=0.1, confidence=0.1)
        know_relation(system, "r1", mastery=0.1, confidence=0.1)
        system.say(answer)
        assert system.wait_for(lambda: len(system.tutor_lines()) == turn)

    assert l6_calls(system) == []
    assert first.children == ()
    assert percept_value(system.env, "current_goal") is first
    assert system.calls()[-1]["prompt_version"] == "facilitator_ec_v7"
    assert "confirm" in system.calls()[-1]["input"]


def test_the_decomposition_never_goes_below_the_maximum_depth(tutor, tmp_path):
    system = start_session(tutor, tmp_path, tracker=interpretation(), speeches=[INSIST, INSIST])
    deepest = percept_value(system.env, "current_goal")
    while deepest.depth < MAX_DEPTH:
        deepest = system.env.createObjective(
            "test", "x", "EC", parent=deepest, target_concepts=deepest.target_concepts, target_relations=()
        )
    system.env.setCurrentObjective("test", deepest)
    know(system, "c2", mastery=0.1, confidence=0.9)

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.say("Comi 3 pedaços de novo")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)

    assert l6_calls(system) == []
    assert deepest.children == ()
    assert percept_value(system.env, "current_goal") is deepest
    assert "insist" in system.calls()[-1]["input"]


def test_phases_that_do_not_start_at_ec_leave_the_tutor_insisting(tutor, tmp_path):
    system = start_session(
        tutor, tmp_path, tracker=interpretation(), speeches=[INSIST, INSIST], phases=("OR", "CA")
    )
    first = percept_value(system.env, "current_goal")
    know(system, "c2", mastery=0.1, confidence=0.9)

    system.say("Comi 3 pedaços")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 2)
    system.say("Comi 3 pedaços de novo")
    assert system.wait_for(lambda: len(system.tutor_lines()) == 3)

    assert first.children == ()
    assert system.orchestrator.running
    assert "insist" in system.calls()[-1]["input"]
