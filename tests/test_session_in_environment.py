from maspy import Percept

from tests.conftest import percept_value


def test_learning_intent_and_finish_request_appear_only_when_set(env):
    assert env.get(Percept("learning_intent"), ck_values=False) is None

    env.setLearningIntent("Communicator", "quero aprender frações")
    env.setFinishRequest("Communicator")

    assert percept_value(env, "learning_intent") == "quero aprender frações"
    assert percept_value(env, "finish_request") is True

    env.clearFinishRequest("Orchestrator")
    env.clearFinishRequest("Orchestrator")


def test_counters_count_and_reset(env):
    env.incrementInsistance("Orchestrator")
    env.incrementInsistance("Orchestrator")
    env.incrementOfftopic("Orchestrator")
    assert percept_value(env, "insistance_counter") == 2
    assert percept_value(env, "offtopic_counter") == 1

    env.resetOfftopic("Orchestrator")
    assert percept_value(env, "offtopic_counter") == 0
    assert percept_value(env, "insistance_counter") == 2


def test_changing_the_current_objective_resets_both_counters(env):
    env.createConcept("Orchestrator", {"id": "c1", "label": "denominador"})
    denominador = percept_value(env, "knowledge_graph").get_concept("c1")
    objective = env.createObjective(
        "Orchestrator", "explicar o denominador", "EC", target_concepts=[denominador], target_relations=[]
    )
    env.incrementInsistance("Orchestrator")
    env.incrementOfftopic("Orchestrator")

    env.setCurrentObjective("Orchestrator", objective)

    assert percept_value(env, "insistance_counter") == 0
    assert percept_value(env, "offtopic_counter") == 0
