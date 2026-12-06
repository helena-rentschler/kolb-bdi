import pytest
from maspy import ActionFailed, Percept

from tests.conftest import percept_value


@pytest.fixture
def troca(env):
    env.createConcept("Orchestrator", {"id": "c1", "label": "troca"})
    return percept_value(env, "knowledge_graph").get_concept("c1")


def _objective(env, troca, **kwargs):
    return env.createObjective(
        "Orchestrator", "explicar a troca", "EC",
        target_concepts=[troca], target_relations=[], **kwargs,
    )


def test_current_objective_starts_empty_and_can_be_set(env, troca):
    assert env.get(Percept("current_goal"), ck_values=False) is None

    objective = _objective(env, troca)
    env.setCurrentObjective("Orchestrator", objective)

    assert percept_value(env, "current_goal") is objective


def test_fulfilling_an_objective_raises_mastery_and_confidence(env, troca):
    objective = _objective(env, troca)

    env.markObjectiveFulfilled("Orchestrator", objective)

    assert objective.status == "fulfilled"
    assert round(troca.mastery, 2) == 0.30
    assert round(troca.confidence, 2) == 0.30


def test_skipping_an_objective_does_not_touch_the_graph(env, troca):
    objective = _objective(env, troca)

    env.markObjectiveSkipped("Orchestrator", objective)

    assert objective.status == "skipped"
    assert (troca.mastery, troca.confidence) == (0.0, 0.0)


def test_a_closed_objective_cannot_be_closed_again_or_become_current(env, troca):
    objective = _objective(env, troca)
    env.markObjectiveSkipped("Orchestrator", objective)

    with pytest.raises(ValueError):
        env.markObjectiveFulfilled("Orchestrator", objective)
    with pytest.raises(ValueError):
        env.setCurrentObjective("Orchestrator", objective)


def test_fulfilling_a_clarification_subobjective_resolves_its_misconception(env, troca):
    message = env.createMessage("Communicator", "uma passada basta", "User")
    misconception = env.createMisconception(
        "Tracker",
        {"description": "uma passada basta", "importance": 0.8, "messages": [message.id],
         "target_concepts": ["c1"]},
    )
    parent = _objective(env, troca)
    clarification = env.createObjective(
        "Orchestrator", "mostrar uma lista que precisa de duas passadas", "EC",
        parent=parent, target_concepts=[troca], target_relations=[],
        kind="clarification", misconception=misconception,
    )

    env.markObjectiveFulfilled("Orchestrator", clarification)

    assert misconception.active is False


def test_first_objective_is_the_first_open_leaf_of_the_ec_branch(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("bubble_sort", "knowledge_graph"))
    tree = env.loadObjectiveTree("Orchestrator", load_mock("bubble_sort", "objective_tree"))

    first = env.selectFirstObjective("Orchestrator")

    assert first is tree.children[0].children[0]


def test_next_kolb_phase_moves_to_the_next_open_sibling_and_fails_at_the_end(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("bubble_sort", "knowledge_graph"))
    tree = env.loadObjectiveTree("Orchestrator", load_mock("bubble_sort", "objective_tree"))
    ec_branch = tree.children[0].children
    env.setCurrentObjective("Orchestrator", ec_branch[0])

    for expected in ec_branch[1:]:
        assert env.selectNextKolbPhase("Orchestrator") is expected

    with pytest.raises(ActionFailed):
        env.selectNextKolbPhase("Orchestrator")
