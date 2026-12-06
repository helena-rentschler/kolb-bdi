from cognitive_environment.KnowledgeGraph import KnowledgeGraph

from tests.conftest import percept_value


def test_messages_are_stored_in_order_with_increasing_ids(env):
    env.createMessage("Communicator", "oi", "User")
    env.createMessage("Communicator", "olá", "System")

    messages = percept_value(env, "messages")

    assert [m.content for m in messages] == ["oi", "olá"]
    assert [m.id for m in messages] == [1, 2]


def test_concepts_and_relations_are_added_to_the_graph(env):
    env.createConcept("Tracker", {"id": "c1", "label": "troca"})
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
    message = env.createMessage("Communicator", "acho que uma passada basta", "User")

    evidence = env.createEvidence(
        "Tracker",
        {"description": "resposta", "type": "Answer", "message": message.id},
    )
    misconception = env.createMisconception(
        "Tracker",
        {"description": "uma passada basta", "importance": 0.8, "messages": [message.id]},
    )

    assert not hasattr(evidence, "confidence")
    assert not hasattr(misconception, "confidence")


def test_evidence_starts_unjudged_and_records_whether_it_fulfills_the_objective(env):
    message = env.createMessage("Communicator", "troca quando o da esquerda é maior", "User")
    evidence = env.createEvidence(
        "Tracker", {"description": "resposta", "type": "Answer", "message": message.id}
    )
    assert evidence.fulfills_objective is None

    evidence.fulfills_objective = True
    env.updateEvidence("Orchestrator", evidence)

    assert env._percept("evidences").values[0].fulfills_objective is True
