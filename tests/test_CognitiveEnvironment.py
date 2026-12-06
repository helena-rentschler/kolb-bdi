import pytest
from maspy import ActionFailed, Percept

from cognitive_environment.KnowledgeGraph import KnowledgeGraph

from tests.conftest import percept_value


def test_messages_are_stored_in_order_with_increasing_ids(env):
    env.createMessage("Communicator", "oi", "User")
    env.createMessage("Communicator", "olá", "System")

    messages = percept_value(env, "messages")

    assert [m.content for m in messages] == ["oi", "olá"]
    assert [m.id for m in messages] == [1, 2]


def test_concepts_and_relations_are_added_to_the_graph(env):
    env.createConcept("Tracker", {"id": "c1", "label": "denominador"})
    env.createConcept("Tracker", {"id": "c2", "label": "comparação"})
    env.createRelation(
        "Tracker",
        {"id": "r1", "type": "depende_de", "concept_a_id": "c1", "concept_b_id": "c2"},
    )

    graph = percept_value(env, "knowledge_graph")

    assert isinstance(graph, KnowledgeGraph)
    assert [c.id for c in graph.concepts] == ["c1", "c2"]
    assert graph.get_relation("r1").concept_b is graph.get_concept("c2")


def test_changing_a_percept_keeps_its_name(env):
    env.createMessage("Communicator", "oi", "User")

    assert env._percept("messages").name == "messages"


def test_evidence_and_misconception_have_no_confidence_of_their_own(env):
    message = env.createMessage("Communicator", "acho que 1/5 é maior que 1/3", "User")

    evidence = env.createEvidence(
        "Tracker",
        {"description": "resposta", "type": "Answer", "message": message.id},
    )
    misconception = env.createMisconception(
        "Tracker",
        {"description": "denominador maior é fração maior", "importance": 0.8, "messages": [message.id]},
    )

    assert not hasattr(evidence, "confidence")
    assert not hasattr(misconception, "confidence")


def test_evidence_starts_unjudged_and_records_whether_it_fulfills_the_objective(env):
    message = env.createMessage("Communicator", "o denominador diz em quantas partes o todo foi dividido", "User")
    evidence = env.createEvidence(
        "Tracker", {"description": "resposta", "type": "Answer", "message": message.id}
    )
    assert evidence.fulfills_objective is None

    evidence.fulfills_objective = True
    env.updateEvidence("Orchestrator", evidence)

    assert env._percept("evidences").values[0].fulfills_objective is True


def _evidence_of(env, text, message_type):
    message = env.createMessage("Communicator", text, "User")
    return env.createEvidence(
        "Tracker", {"description": text, "type": message_type, "message": message.id}
    )


def test_only_an_answer_evidence_waits_for_judgement(env):
    _evidence_of(env, "o que é denominador?", "Question")
    assert env.get(Percept("evidence_to_judge"), ck_values=False) is None

    _evidence_of(env, "é o número de baixo", "Answer")

    assert percept_value(env, "evidence_to_judge") == 2


def test_recording_the_judgement_sets_the_evidence_and_clears_the_pending_mark(env):
    evidence = _evidence_of(env, "é o número de baixo", "Answer")

    env.recordFulfilment("Orchestrator", evidence.message.id, True)

    assert evidence.fulfills_objective is True
    assert env.get(Percept("evidence_to_judge"), ck_values=False) is None


def test_a_judgement_of_an_unknown_message_fails_the_action(env):
    with pytest.raises(ActionFailed):
        env.recordFulfilment("Orchestrator", 99, True)


def _graph_with_one_concept(env):
    env.createConcept("Tracker", {"id": "c1", "label": "denominador"})
    return percept_value(env, "knowledge_graph").get_concept("c1")


def test_evidence_raises_confidence_but_not_mastery(env):
    concept = _graph_with_one_concept(env)
    message = env.createMessage("Communicator", "o de baixo é o denominador", "User")

    env.createEvidence(
        "Tracker",
        {"description": "menciona denominador", "type": "Answer", "message": message.id,
         "target_concepts": ["c1"]},
    )

    assert round(concept.confidence, 2) == 0.30
    assert concept.mastery == 0.0


def test_misconception_lowers_mastery_and_raises_confidence(env):
    concept = _graph_with_one_concept(env)
    concept.mastery = 0.5
    first = env.createMessage("Communicator", "denominador maior é fração maior", "User")

    misconception = env.createMisconception(
        "Tracker",
        {"description": "denominador maior é fração maior", "importance": 0.8, "messages": [first.id],
         "target_concepts": ["c1"]},
    )
    assert round(concept.mastery, 2) == 0.35
    assert round(concept.confidence, 2) == 0.30

    again = env.createMessage("Communicator", "é só passar uma vez", "User")
    env.reinforceMisconception("Tracker", misconception, again.id)

    assert len(misconception.messages) == 2
    assert round(concept.mastery, 3) == 0.245
