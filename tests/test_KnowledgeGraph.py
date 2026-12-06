import pytest

from cognitive_environment.KnowledgeGraph import Concept, KnowledgeGraph


@pytest.fixture
def graph_and_concept():
    graph = KnowledgeGraph()
    concept = Concept("c1", "denominador")
    graph.add_concept(concept)
    return graph, concept


def test_concepts_start_with_zero_mastery_and_confidence():
    concept = Concept("c1", "denominador")
    assert (concept.mastery, concept.confidence) == (0.0, 0.0)


def test_three_fulfilments_then_a_misconception(graph_and_concept):
    graph, concept = graph_and_concept

    values = []
    for _ in range(3):
        graph.raise_mastery(concept)
        values.append(round(concept.mastery, 2))
    graph.lower_mastery(concept)

    assert values == [0.30, 0.51, 0.66]
    assert round(concept.mastery, 2) == 0.46


def test_confidence_passes_confidence_min_on_the_third_evidence(graph_and_concept):
    graph, concept = graph_and_concept

    values = []
    for _ in range(3):
        graph.add_evidence(concept)
        values.append(round(concept.confidence, 2))

    assert values == [0.30, 0.51, 0.66]


def test_mastery_stays_between_zero_and_one(graph_and_concept):
    graph, concept = graph_and_concept
    for _ in range(50):
        graph.raise_mastery(concept)
    assert 0.0 <= concept.mastery <= 1.0
    for _ in range(50):
        graph.lower_mastery(concept)
    assert 0.0 <= concept.mastery <= 1.0
