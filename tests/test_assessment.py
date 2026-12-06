import pytest

from cognitive_environment.KnowledgeGraph import Concept
from cognitive_environment.assessment import is_off_topic, lacuna, relevance_to_objective, weight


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
