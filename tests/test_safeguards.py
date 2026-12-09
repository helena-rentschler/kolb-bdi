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
from tests.conftest import first_ec_objective, speech_parts
from tools.check_test_case import load_checker

GOOD = "Imagine uma pizza dividida em 4 partes iguais. Quantas partes você comeria?"
OTHER = "Pegue uma folha e dobre ao meio. O que você vê?"
HONEST = {"reveals_answer": False, "evidence": ""}
LEAKS = {"reveals_answer": True, "evidence": "entrega a regra"}


def speech(text=GOOD, test_case=None, kind="new_objective", phase="EC"):
    return speech_parts(text, kind, phase, test_case)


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
    "question",
    ["Você já fez isso alguma vez?", "Consegue imaginar a pizza?", "Será que dá certo?", "Você sabe dividir?",
     "Com o desenho, você consegue ver se 3/8 ou 2/4 é maior?"],
)
def test_a_closing_question_answered_with_yes_or_no_fails(question):
    verdict = check_shape(f"Pense numa pizza dividida em 4. {question}")

    assert not verdict.ok
    assert "sim ou não" in verdict.reason


def test_an_open_closing_question_that_mentions_ja_passes():
    assert check_shape("Pense numa pizza dividida em 4. Como você já faria essa divisão?").ok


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
    agent = facilitator({CallPoint.L8: [speech("A resposta é 3/4. Entendeu?")] * 2, CallPoint.L8J: HONEST})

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


def test_a_speech_rejected_only_for_repetition_is_used_instead_of_the_generic_fallback(facilitator):
    """Sessão 4: a 2ª tentativa só lembrava uma fala recente; a reserva genérica, pior e também
    repetida, foi para o aluno. A fala que só se parece com outra passou por todas as outras regras."""
    agent = facilitator({CallPoint.L8: [speech(), speech()], CallPoint.L8J: HONEST})

    assert agent.safe_text(request([Message(2, "System", GOOD)])) == GOOD


def test_a_repeated_speech_that_reveals_the_answer_still_goes_to_the_fallback(facilitator):
    agent = facilitator({CallPoint.L8: [speech(), speech()], CallPoint.L8J: LEAKS})

    assert agent.safe_text(request([Message(2, "System", GOOD)])) in {e.text for e in load_examples()}


def test_the_fallback_of_a_clarification_does_not_show_the_internal_text_to_the_student(facilitator):
    """Sessão 5: a reserva disse "Vamos tentar por outro caminho: esclarecer: acha que o sol 'queima a água'"."""
    from dataclasses import replace

    agent = facilitator({CallPoint.L8: [None, None]}, generate_subject=True)
    clarifying = replace(
        build_compose_request("insist", first_ec_objective(), ()),
        objective="Esclarecer: acha que o sol queima a água",
    )

    text = agent.safe_text(clarifying)

    assert "sclarecer" not in text and "queima" not in text


def test_a_recognition_already_said_in_a_recent_speech_is_dropped():
    """Sessão 10: "Você acha que o sol puxa a água da roupa…" abriu três falas seguidas."""
    from llm.forms import facilitator_form
    from llm.safeguards import without_repeated_recognition

    form = facilitator_form("insist", "EC")
    parts = form.model_validate({
        "reconhecimento": "Você acha que o sol puxa a água da roupa e, no dia nublado, ele não puxa.",
        "situacao": "Pense numa camiseta no varal num dia de vento.",
        "pergunta": "O que acontece com a água dela?",
        "kind": "insist", "phase": "EC", "test_case": None,
    })
    recent = ("Você acha que o sol puxa a água da roupa e, no dia nublado, ele não puxa. "
              "A água vira vapor. Como o calor chega à roupa?",)

    kept = without_repeated_recognition(parts, recent)
    assert kept.to_output().text == "Pense numa camiseta no varal num dia de vento. O que acontece com a água dela?"
    assert without_repeated_recognition(parts, ("Imagine uma pizza. Quantas partes?",)) is parts


def test_a_recognition_with_a_number_the_student_did_not_say_is_dropped():
    """Sessão 11: o aluno disse "20% de 50 reais é 20 reais" e o tutor reconheceu "calculou R$ 10"."""
    from llm.forms import facilitator_form
    from llm.safeguards import without_invented_numbers

    form = facilitator_form("insist", "EC")
    parts = lambda recognition: form.model_validate({
        "reconhecimento": recognition,
        "situacao": "Imagine o tênis de 50 reais com o cartaz de 20%.",
        "pergunta": "Como você descobre quanto sai do preço?",
        "kind": "insist", "phase": "EC", "test_case": None,
    })
    history = ("Tutor: Imagine um produto de R$ 100.", "Aluno: 20% de 50 reais é 20 reais, porque é 20%, ué")

    invented = parts("Você citou um tênis de R$ 50 e calculou que o desconto seria de R$ 10.")
    assert without_invented_numbers(invented, history).reconhecimento == ""
    faithful = parts("Você disse que 20% de 50 reais dá 20 reais.")
    assert without_invented_numbers(faithful, history) is faithful


def test_an_opening_recognition_that_sets_the_scene_keeps_its_numbers():
    """Sessão 12: sem conta do aluno, o reconhecimento trazia o cenário (calça de R$ 80) e,
    tirado, a situação ficou com "essa calça" sem calça."""
    from llm.forms import facilitator_form
    from llm.safeguards import without_invented_numbers

    parts = facilitator_form("new_objective", "EC").model_validate({
        "reconhecimento": "Você quer aprender desconto, como numa calça de R$ 80,00 com 15% de desconto.",
        "situacao": "Imagine que você vê essa calça na loja.",
        "pergunta": "Como você descobre quanto sai do preço?",
        "kind": "new_objective", "phase": "EC", "test_case": None,
    })
    history = ("Tutor: Olá! O que você quer aprender hoje?", "Aluno: quero aprender porcentagem, tipo desconto de loja")

    assert without_invented_numbers(parts, history) is parts


def test_a_hint_without_a_statement_in_the_situation_fails():
    """Sessão 14: a "pista" veio toda em pergunta; o conserto tirou a pergunta da situação e não
    sobrou fato nenhum."""
    from llm.forms import facilitator_form
    from llm.safeguards import check_hint_states_a_fact

    form = facilitator_form("relieve_load", "EC")
    base = {"reconhecimento": "Você disse que não sabe.", "pergunta": "O que acontece com os pedaços?",
            "kind": "relieve_load", "phase": "EC", "test_case": None}
    only_questions = form.model_validate(base | {"situacao": "Duas pizzas.", "pista": "Qual é maior?"})
    with_fact = form.model_validate(base | {"situacao": "Duas pizzas.", "pista": "Quanto mais partes, menor fica cada pedaço."})

    verdict = check_hint_states_a_fact(only_questions)
    assert not verdict.ok and "afirme" in verdict.reason
    assert check_hint_states_a_fact(with_fact).ok


@pytest.mark.parametrize(
    "recognition, expected",
    [
        ("Você concluiu que 1/2 é maior que 1/3.", "Isso mesmo: você concluiu que 1/2 é maior que 1/3."),
        ("Certo: 1/2 é maior que 1/3.", "Certo: 1/2 é maior que 1/3."),
        ("Isso mesmo, você acertou.", "Isso mesmo, você acertou."),
        ("", ""),
    ],
)
def test_a_speech_after_an_achievement_starts_by_confirming_it(recognition, expected):
    """Sessão 16: o aluno perguntou "1/2 é maior que 1/3? é isso?", cumpriu o objetivo, e a fala
    só repetiu a conclusão dele, sem dizer que estava certa."""
    from llm.forms import facilitator_form
    from llm.safeguards import with_confirmation

    parts = facilitator_form("new_objective", "OR").model_validate({
        "reconhecimento": recognition, "situacao": "Agora pense numa barra em 4 partes.",
        "pergunta": "O que 1/4 representa?", "kind": "new_objective", "phase": "OR", "test_case": None,
    })

    assert with_confirmation(parts, "1/2 é maior que 1/3").reconhecimento == expected
    assert with_confirmation(parts, None) is parts


def test_the_judge_knows_a_hint_may_state_a_fact():
    """Sessão 16: o juiz reprovou a pista "Quanto mais partes iguais a barra tem, menor fica cada
    pedaço" como resposta entregue."""
    from llm.prompts import load_prompt
    from llm.safeguards import JUDGE_PROMPT, JUDGE_VERSION

    request = build_compose_request("relieve_load", first_ec_objective(), [])
    text = load_prompt(JUDGE_PROMPT, JUDGE_VERSION).render(request.prompt_variables() | {"fala": "Uma pista. Qual?"})
    assert "Tipo de fala: relieve_load" in text
    assert "pista" in text and "$" not in text
