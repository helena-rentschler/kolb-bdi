import shutil

from maspy import Belief

from llm.LLMClient import CallPoint
from llm.prompts import PROMPTS_DIR
from tests.conftest import percept_value
from tests.test_facilitators import INTENT, speech, tutor  # noqa: F401 (fixture)
from tests.test_orchestrator_decomposition import HINT, REINFORCE, STALLED, know, know_relation, stall
from tests.test_orchestrator_fulfilment import INSIST, interpretation, judgement

NEXT_REINFORCE = speech("reinforce", "OR", "O que você nota na pizza dividida?")
LAST_REINFORCE = speech("reinforce", "CA", "Como você explicaria o que o 3 e o 4 contam?")
BACK_TO_PARENT_TEXT = "Voltando à pizza: que fração você comeu?"
BACK_TO_PARENT = speech("new_objective", "EC", BACK_TO_PARENT_TEXT)
AGAIN = speech("reinforce", "EC", "Tente de novo com a pizza inteira. Em quantas partes ela foi dividida?")
AGAIN_CA = speech("reinforce", "CA", "Pense no bolo cortado em 6 pedaços iguais. Como você explicaria o que o 6 conta?")
ONCE_MORE_CA = speech("reinforce", "CA", "Uma barra de chocolate tem 5 quadradinhos. O que cada número de 2/5 diz sobre ela?")
ONCE_MORE = speech("reinforce", "EC", "Agora uma laranja em gomos: se ela tem 10 gomos e você come 4, como diria quanto comeu?")

MESSAGE = "A pizza tem 4 partes iguais e eu comi 3 delas"


def fulfilment(open_ids, fulfilled, quote=MESSAGE):
    return {
        "fulfilled_ids": list(fulfilled),
        "quotes": {i: (quote if i in fulfilled else "") for i in open_ids},
    }


def start_reinforcing(tutor, tmp_path, *, speeches):
    """Três respostas travadas (insistir, pista do CA) decompõem o objetivo em reforços EC, OR e CA."""
    prompts = tmp_path / "prompts"
    shutil.copytree(PROMPTS_DIR, prompts)
    (prompts / "lacuna_phases_v2.md").write_text("$lacuna $mensagem", encoding="utf-8")
    (prompts / "reinforcement_fulfilment_v1.md").write_text("$reforcos | $mensagem", encoding="utf-8")
    system = tutor(
        {
            CallPoint.L3: interpretation(),
            CallPoint.L4: judgement(False),
            CallPoint.L5: [],
            CallPoint.L6: {"phases": ["EC", "OR", "CA"]},
            CallPoint.L8: [speech(), INSIST, HINT, REINFORCE, *speeches],
        }
    )
    system.llm.prompts_dir = prompts
    system.say(INTENT)
    assert system.wait_for(lambda: len(system.tutor_lines()) == 1)
    parent = percept_value(system.env, "current_goal")
    know(system, "c2", mastery=0.1, confidence=0.9)
    # Três evidências dão confiança a c3 e r1: dominados, ficam fora da lacuna, que é só c2.
    know(system, "c3", mastery=0.9, confidence=0.9)
    know_relation(system, "r1", mastery=0.9, confidence=0.9)
    stall(system)
    return system, parent, [c.id for c in parent.children]


def answer(system, ids, fulfilled, lines):
    system.llm._responses[CallPoint.L5].append(fulfilment(ids, fulfilled))
    system.say(MESSAGE)
    # `lines` conta a partir da sessão do main, que decompunha uma fala antes (sem a pista do CA).
    assert system.wait_for(lambda: len(system.tutor_lines()) == lines + 1)


def l_calls(system, point):
    return [c for c in system.calls() if c["call_point"] == point]


def test_with_open_reinforcements_the_answer_goes_to_l5_and_not_to_l4(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(tutor, tmp_path, speeches=[NEXT_REINFORCE])
    l4_before = len(l_calls(system, "L4"))

    answer(system, [ec, or_, ca], [ec], 4)

    assert len(l_calls(system, "L4")) == l4_before
    (l5,) = l_calls(system, "L5")
    assert MESSAGE in l5["input"]
    assert all(i in l5["input"] for i in (ec, or_, ca))
    evidence = percept_value(system.env, "evidences")[-1]
    assert evidence.fulfills_objective is True


def test_each_fulfilled_reinforcement_closes_and_the_session_moves_to_the_next_open_one(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[NEXT_REINFORCE, LAST_REINFORCE]
    )
    first, second, third = parent.children
    before = percept_value(system.env, "knowledge_graph").get_concept("c2").mastery

    answer(system, [ec, or_, ca], [ec], 4)

    assert first.status == "fulfilled" and second.is_open
    assert percept_value(system.env, "knowledge_graph").get_concept("c2").mastery > before
    assert percept_value(system.env, "current_goal") is second
    assert percept_value(system.env, "current_goal_kind") == "reinforcement"
    last = system.calls()[-1]
    assert last["prompt_version"] == "facilitator_or_v7" and "reinforce" in last["input"]

    answer(system, [or_, ca], [or_], 5)

    assert second.status == "fulfilled" and third.is_open
    assert percept_value(system.env, "current_goal") is third
    l5_second = l_calls(system, "L5")[1]
    assert ec not in l5_second["input"] and ca in l5_second["input"]
    assert system.calls()[-1]["prompt_version"] == "facilitator_ca_v7"


def test_the_last_fulfilled_reinforcement_closes_the_gap_and_returns_to_the_parent(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[NEXT_REINFORCE, LAST_REINFORCE, BACK_TO_PARENT]
    )
    answer(system, [ec, or_, ca], [ec], 4)
    answer(system, [or_, ca], [or_], 5)
    system.env.incrementInsistance("test")
    system.env.incrementOfftopic("test")

    answer(system, [ca], [ca], 6)

    assert all(c.status == "fulfilled" for c in parent.children)
    assert parent.is_open
    assert percept_value(system.env, "current_goal") is parent
    assert percept_value(system.env, "current_goal_kind") == "normal"
    assert parent.kolb_phase == "EC"
    assert percept_value(system.env, "insistance_counter") == 0
    assert percept_value(system.env, "offtopic_counter") == 0
    assert system.tutor_lines()[-1] == BACK_TO_PARENT_TEXT
    last = system.calls()[-1]
    assert last["prompt_version"] == "facilitator_ec_v7" and "new_objective" in last["input"]


def test_one_message_can_fulfil_several_reinforcements_at_once(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[LAST_REINFORCE]
    )
    first, second, third = parent.children

    answer(system, [ec, or_, ca], [ec, or_], 4)

    assert first.status == second.status == "fulfilled"
    assert third.is_open
    assert percept_value(system.env, "current_goal") is third
    assert len(l_calls(system, "L5")) == 1


def test_one_message_that_fulfils_all_the_reinforcements_returns_to_the_parent(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(tutor, tmp_path, speeches=[BACK_TO_PARENT])

    answer(system, [ec, or_, ca], [ec, or_, ca], 4)

    assert all(c.status == "fulfilled" for c in parent.children)
    assert percept_value(system.env, "current_goal") is parent
    assert system.tutor_lines()[-1] == BACK_TO_PARENT_TEXT


def test_an_answer_that_fulfils_none_keeps_the_reinforcement_and_asks_again(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(tutor, tmp_path, speeches=[AGAIN])
    first = parent.children[0]

    answer(system, [ec, or_, ca], [], 4)

    assert all(c.is_open for c in parent.children)
    assert percept_value(system.env, "current_goal") is first
    evidence = percept_value(system.env, "evidences")[-1]
    assert evidence.fulfills_objective is False
    assert "reinforce" in system.calls()[-1]["input"]
    assert percept_value(system.env, "knowledge_graph").get_concept("c2").mastery == 0.1


def test_an_invalid_l5_output_leaves_the_reinforcements_open(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(tutor, tmp_path, speeches=[])
    system.llm._responses[CallPoint.L5].append({"fulfilled_ids": ["o99"], "quotes": {}})

    system.say(MESSAGE)

    assert system.wait_for(lambda: len(l_calls(system, "L5")) >= 1)
    assert all(c.is_open for c in parent.children)
    assert system.orchestrator.running


def test_a_reinforcement_not_fulfilled_after_the_threshold_is_skipped_for_the_next_one(tutor, tmp_path):
    """Diagrama: sem reforço cumprido, insiste até INSISTANCE_THRESHOLD; depois, próxima fase."""
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[AGAIN, ONCE_MORE, NEXT_REINFORCE]
    )
    first, second, third = parent.children

    answer(system, [ec, or_, ca], [], 4)
    assert percept_value(system.env, "current_goal") is first
    assert percept_value(system.env, "insistance_counter") == 1
    answer(system, [ec, or_, ca], [], 5)
    assert percept_value(system.env, "current_goal") is first
    assert percept_value(system.env, "insistance_counter") == 2

    answer(system, [ec, or_, ca], [], 6)

    assert first.status == "skipped"
    assert percept_value(system.env, "current_goal") is second
    assert percept_value(system.env, "insistance_counter") == 0
    last = system.calls()[-1]
    assert last["prompt_version"] == "facilitator_or_v7" and "reinforce" in last["input"]


def test_skipping_the_last_reinforcement_returns_to_the_parent(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[LAST_REINFORCE, AGAIN_CA, ONCE_MORE_CA, BACK_TO_PARENT]
    )
    answer(system, [ec, or_, ca], [ec, or_], 4)

    for lines in (5, 6, 7):
        answer(system, [ca], [], lines)

    assert parent.children[2].status == "skipped"
    assert percept_value(system.env, "current_goal") is parent
    assert system.tutor_lines()[-1] == BACK_TO_PARENT_TEXT


SKIPPED_REINFORCE = speech("skipped", "OR", "Tudo bem. O que você nota na pizza dividida?")
SKIPPED_BACK_TEXT = "Tudo bem, voltando à pizza: que fração você comeu?"


def test_a_reinforcement_skipped_by_the_student_moves_to_the_next_one(tutor, tmp_path):
    system, parent, _ = start_reinforcing(tutor, tmp_path, speeches=[SKIPPED_REINFORCE])
    first, second, _ = parent.children

    system.communicator.add(Belief("Finish_requested"))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 5)
    assert first.status == "skipped"
    assert percept_value(system.env, "current_goal") is second
    assert "skipped" in system.calls()[-1]["input"]


def test_skipping_the_last_open_reinforcement_returns_to_the_parent(tutor, tmp_path):
    system, parent, (ec, or_, ca) = start_reinforcing(
        tutor, tmp_path, speeches=[LAST_REINFORCE, speech("skipped", "EC", SKIPPED_BACK_TEXT)]
    )
    answer(system, [ec, or_, ca], [ec, or_], 4)

    system.communicator.add(Belief("Finish_requested"))

    assert system.wait_for(lambda: len(system.tutor_lines()) == 6)
    assert parent.children[2].status == "skipped"
    assert parent.is_open
    assert percept_value(system.env, "current_goal") is parent
    assert system.tutor_lines()[-1] == SKIPPED_BACK_TEXT