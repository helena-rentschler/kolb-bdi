import pytest

from cognitive_environment.KnowledgeGraph import Concept
from cognitive_environment.assessment import (
    quote_touches_objective,
    behavior_load,
    cognitive_load,
    is_off_topic,
    lacuna,
    relevance_to_objective,
    weight,
)


def concept(cid, *, importance=1.0, mastery=0.0, confidence=0.0):
    return Concept(cid, cid, mastery=mastery, confidence=confidence, importance=importance)


def test_weight_follows_the_formula():
    c = concept("c", importance=0.8, mastery=0.5, confidence=1.0)
    assert weight(c) == pytest.approx(0.8 * 0.5 * 1.0)
    assert weight(concept("d", confidence=0.0)) == pytest.approx(0.5)


def test_relevance_is_the_share_of_weight_inside_the_objective():
    denominador, numerador, porcentagem = concept("denominador"), concept("numerador"), concept("porcentagem")

    assert relevance_to_objective([denominador, numerador], [denominador, numerador]) == 1.0
    assert relevance_to_objective([denominador, porcentagem], [denominador]) == pytest.approx(0.5)
    assert relevance_to_objective([porcentagem], [denominador]) == 0.0


def test_a_message_with_no_targets_has_zero_relevance_and_is_off_topic():
    relevance = relevance_to_objective([], [concept("denominador")])
    assert relevance == 0.0
    assert is_off_topic(relevance)


def test_mastered_concepts_weigh_less():
    dominado = concept("dominado", mastery=0.9)
    fraco = concept("fraco", mastery=0.1)
    assert relevance_to_objective([dominado, fraco], [fraco]) > 0.8


def test_lacuna_keeps_only_confident_targets_with_the_lowest_mastery():
    incerto = concept("incerto", mastery=0.0, confidence=0.3)
    fraco = concept("fraco", mastery=0.2, confidence=0.7)
    medio = concept("medio", mastery=0.5, confidence=0.9)

    assert lacuna([incerto, fraco, medio]) == (fraco,)


def test_lacuna_is_empty_when_no_target_is_confident_enough():
    assert lacuna([concept("a", confidence=0.5), concept("b", confidence=0.1)]) == ()


def behavior(**changes):
    signals = dict(
        insistance=0,
        offtopic=0,
        help_requests=0,
        window=3,
        length=40,
        previous_lengths=[],
        misconception_reappeared=False,
    )
    return behavior_load(**(signals | changes))


def test_behavior_load_is_zero_without_signals_and_one_with_all_of_them():
    assert behavior() == 0
    assert behavior(
        insistance=2, offtopic=2, help_requests=3, length=5, previous_lengths=[40, 60],
        misconception_reappeared=True,
    ) == pytest.approx(1.0)


def test_each_behavior_signal_weighs_a_fifth():
    assert behavior(insistance=1) == pytest.approx(0.5 / 5)
    assert behavior(offtopic=2) == pytest.approx(1 / 5)
    assert behavior(help_requests=1) == pytest.approx(1 / 3 / 5)
    assert behavior(misconception_reappeared=True) == pytest.approx(1 / 5)


def test_counters_beyond_their_limits_do_not_pass_one():
    assert behavior(insistance=9, offtopic=9, help_requests=9) == pytest.approx(3 / 5)


def test_a_message_half_the_usual_size_counts_as_shortening_but_the_first_does_not():
    assert behavior(length=20, previous_lengths=[40, 40]) == pytest.approx(1 / 5)
    assert behavior(length=21, previous_lengths=[40, 40]) == 0
    assert behavior(length=1, previous_lengths=[]) == 0


def test_final_load_mixes_text_and_behavior_with_alpha():
    assert cognitive_load(1.0, 0.0) == pytest.approx(0.5)
    assert cognitive_load(0.0, 1.0) == pytest.approx(0.5)
    assert cognitive_load(0.4, 0.8) == pytest.approx(0.6)


def test_a_clear_doubt_puts_the_load_at_least_at_the_doubt_load():
    from cognitive_environment.constants import DOUBT_LOAD

    assert cognitive_load(1 / 6, 0.0, doubt=True) == pytest.approx(DOUBT_LOAD)
    assert cognitive_load(1.0, 1.0, doubt=True) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "quote, objective, touches",
    [
        ("qual o melhor time de futebol?", "Formular o que o numerador e o denominador significam", False),
        ("20% de 50 nao eh 20?", "Ver uma camiseta de 50 reais com 20% de desconto e dizer quanto custa", True),
        ("Comi 3 pedaços", "Dividir uma pizza em 4 partes iguais, comer 3 e dizer que fração foi comida", True),
        ("o que é denominador?", "Formular o que o numerador e o denominador significam", True),
        ("as frações", "Comparar frações com o mesmo denominador", True),
        ("hoje está chovendo", "Dividir uma pizza em 4 partes iguais", False),
    ],
)
def test_a_quote_touches_the_objective_only_through_a_content_word_or_number(quote, objective, touches):
    assert quote_touches_objective(quote, objective) is touches
