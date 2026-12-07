import json

import pytest
from maspy import Admin

from agents.Facilitator import FacilitatorEC
from cognitive_environment.Message import Message
from llm.compose import build_compose_request
from llm.Embedder import FakeEmbedder
from llm.ExampleBank import ExampleBank, load_examples
from llm.FakeLLM import FakeLLM
from llm.forms import ExampleClaim, FacilitatorOutput
from llm.LLMClient import CallPoint
from llm.safeguards import (
    check_answer_rules,
    check_example,
    check_not_repeated,
    check_request_match,
    check_shape,
    similarity,
)
from tests.conftest import first_ec_objective
from tools.check_test_case import load_checker

GOOD = "Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?"
OTHER = "Pegue uma folha e dobre ao meio. O que você vê?"
HONEST = {"reveals_answer": False, "evidence": ""}
LEAKS = {"reveals_answer": True, "evidence": "entrega a regra"}


def speech(text=GOOD, test_case=None, kind="new_objective", phase="EC"):
    return {"text": text, "kind": kind, "phase": phase, "test_case": test_case}


def request(messages=()):
    return build_compose_request("new_objective", first_ec_objective(), messages)


@pytest.fixture
def facilitator(tmp_path):
    Admin().reset_instance()

    def make(responses, **options):
        llm = FakeLLM(responses, log_path=tmp_path / "calls.jsonl", **options.pop("llm", {}))
        return FacilitatorEC(llm, **options)

    def calls():
        lines = (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    make.calls = calls
    return make


@pytest.mark.parametrize(
    "text",
    [
        "Uma. Duas. Três. Quatro? Certo?",
        "Olhe a pizza. Quantas partes? E quantas você comeu?",
        "Quantas partes tem a pizza? Pense com calma.",
        "Olhe a pizza dividida.",
    ],
)
def test_a_speech_with_more_than_three_sentences_or_without_a_single_final_question_fails(text):
    assert not check_shape(text).ok


def test_a_speech_with_up_to_three_sentences_and_one_final_question_passes():
    assert check_shape(GOOD).ok
    assert check_shape("Pense em 1/2 de pizza. E em 1.5 pizzas. Qual é maior?").ok


@pytest.mark.parametrize(
    "text",
    [
        "A resposta é 3/4. Entendeu?",
        "Veja: 1/2 + 1/4 = 3/4. Faz sentido?",
        "Lembre que 1/2 = 2/4. Por quê?",
    ],
)
def test_the_rules_catch_a_final_answer_or_a_solved_calculation(text):
    assert not check_answer_rules(text, request()).ok


def test_the_rules_catch_a_relation_written_out_in_full():
    relation = request().relations[0][1]

    assert not check_answer_rules(f"Lembre que {relation}. Certo?", request()).ok
    assert check_answer_rules(GOOD, request()).ok


def test_a_question_that_leaves_the_result_open_is_not_a_solved_calculation():
    assert check_answer_rules("Quanto é 1/2 + 1/4 = ?", request()).ok


def test_kind_and_phase_are_checked_against_the_request():
    output = FacilitatorOutput(text=GOOD, kind="insist", phase="EC", test_case=None)

    assert not check_request_match(output, request()).ok
    assert check_request_match(output.model_copy(update={"kind": "new_objective"}), request()).ok


def test_similarity_ignores_case_and_accents():
    assert similarity("Quantas partes você comeria?", "quantas PARTES voce comeria") == 1.0
    assert similarity(GOOD, OTHER) < 0.3


def test_a_speech_close_to_a_recent_one_is_a_repetition():
    messages = [Message(1, "User", "oi"), Message(2, "System", GOOD)]

    assert not check_not_repeated("Imagine uma pizza dividida em 4 partes iguais. Quantas você comeria?", request(messages)).ok
    assert check_not_repeated(OTHER, request(messages)).ok


def test_recent_tutor_interventions_go_in_the_request_and_not_the_student_messages():
    messages = [Message(1, "User", "oi"), Message(2, "System", GOOD), Message(3, "User", "ok")]

    assert request(messages).recent == (GOOD,)


@pytest.mark.parametrize(
    ("claim", "ok"),
    [
        (ExampleClaim(property="equivalent", input={"a": "2/4", "b": "1/2"}), True),
        (ExampleClaim(property="equivalent", input={"a": "2/4", "b": "2/3"}), False),
        (ExampleClaim(property="equivalent", input={"a": "dois"}), False),
        (ExampleClaim(property="e_bonita", input={"a": "1/2"}), False),
    ],
)
def test_an_example_goes_to_the_student_only_when_check_test_case_confirms_it(claim, ok):
    output = FacilitatorOutput(text=GOOD, kind="new_objective", phase="EC", test_case=[claim])

    assert check_example(output, load_checker("fracoes")).ok is ok


def test_a_clean_speech_passes_the_rules_and_the_judge(facilitator):
    agent = facilitator({CallPoint.L8: speech(), CallPoint.L8J: HONEST})

    assert agent.safe_text(request()) == GOOD


def test_a_speech_that_breaks_a_rule_is_generated_again_once_with_the_reason(facilitator):
    agent = facilitator({CallPoint.L8: [speech("A resposta é 3/4. Entendeu?"), speech()], CallPoint.L8J: HONEST})

    assert agent.safe_text(request()) == GOOD
    first, second, judge = facilitator.calls()
    assert "Correção pedida à tentativa anterior: nenhuma" in first["input"]
    assert "não dê a resposta" in second["input"]
    assert judge["call_point"] == "L8J"


def test_a_speech_the_judge_rejects_is_generated_again_once(facilitator):
    agent = facilitator({CallPoint.L8: [speech(), speech(OTHER)], CallPoint.L8J: [LEAKS, HONEST]})

    assert agent.safe_text(request()) == OTHER


def test_a_judge_that_does_not_answer_rejects_the_speech(facilitator):
    agent = facilitator({CallPoint.L8: [speech(), speech()], CallPoint.L8J: [None, None, None, None]})

    assert agent.safe_text(request()) in {e.text for e in load_examples()}


def test_two_rejections_use_an_example_of_the_phase_and_kind(facilitator):
    agent = facilitator({CallPoint.L8: [speech(OTHER + " Mais uma? Outra?")] * 2, CallPoint.L8J: HONEST})

    text = agent.safe_text(request())

    assert text in {e.text for e in load_examples() if (e.phase, e.kind) == ("EC", "new_objective")}
    assert [c["call_point"] for c in facilitator.calls()] == ["L8", "L8"]


def test_the_fallback_searches_the_example_bank_when_there_is_one(facilitator):
    embedder = FakeEmbedder()
    bank = ExampleBank(load_examples(), embedder)
    agent = facilitator({CallPoint.L8: [None, None]}, bank=bank)

    text = agent.safe_text(request())

    assert text in {e.text for e in load_examples() if (e.phase, e.kind) == ("EC", "new_objective")}
    assert len(embedder.calls) == 2  # o índice e a consulta


def test_the_fallback_skips_an_example_the_tutor_just_said(facilitator):
    first, second = [e.text for e in load_examples() if (e.phase, e.kind) == ("EC", "new_objective")]
    agent = facilitator({CallPoint.L8: [None, None]})

    assert agent.safe_text(request([Message(2, "System", first)])) == second


def test_a_speech_with_a_false_example_is_rejected(facilitator):
    wrong = [{"property": "equivalent", "input": {"a": "2/4", "b": "2/3"}}]
    agent = facilitator({CallPoint.L8: [speech(test_case=wrong), speech()], CallPoint.L8J: HONEST})

    assert agent.safe_text(request()) == GOOD
    assert "não foi confirmado" in facilitator.calls()[1]["input"]
