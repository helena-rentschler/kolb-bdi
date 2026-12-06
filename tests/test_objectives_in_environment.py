import pytest
from maspy import ActionFailed, Percept

from tests.conftest import percept_value


@pytest.fixture
def denominador(env):
    env.createConcept("Orchestrator", {"id": "c1", "label": "denominador"})
    return percept_value(env, "knowledge_graph").get_concept("c1")


def _objective(env, denominador, **kwargs):
    return env.createObjective(
        "Orchestrator", "explicar o denominador", "EC",
        target_concepts=[denominador], target_relations=[], **kwargs,
    )


def test_current_objective_starts_empty_and_can_be_set(env, denominador):
    assert env.get(Percept("current_goal"), ck_values=False) is None

    objective = _objective(env, denominador)
    env.setCurrentObjective("Orchestrator", objective)

    assert percept_value(env, "current_goal") is objective


def test_fulfilling_an_objective_raises_mastery_and_confidence(env, denominador):
    objective = _objective(env, denominador)

    env.markObjectiveFulfilled("Orchestrator", objective)

    assert objective.status == "fulfilled"
    assert round(denominador.mastery, 2) == 0.30
    assert round(denominador.confidence, 2) == 0.30


def test_skipping_an_objective_does_not_touch_the_graph(env, denominador):
    objective = _objective(env, denominador)

    env.markObjectiveSkipped("Orchestrator", objective)

    assert objective.status == "skipped"
    assert (denominador.mastery, denominador.confidence) == (0.0, 0.0)


def test_a_closed_objective_cannot_be_closed_again_or_become_current(env, denominador):
    objective = _objective(env, denominador)
    env.markObjectiveSkipped("Orchestrator", objective)

    with pytest.raises(ValueError):
        env.markObjectiveFulfilled("Orchestrator", objective)
    with pytest.raises(ValueError):
        env.setCurrentObjective("Orchestrator", objective)


def test_fulfilling_a_clarification_subobjective_resolves_its_misconception(env, denominador):
    message = env.createMessage("Communicator", "denominador maior é fração maior", "User")
    misconception = env.createMisconception(
        "Tracker",
        {"description": "denominador maior é fração maior", "importance": 0.8, "messages": [message.id],
         "target_concepts": ["c1"]},
    )
    parent = _objective(env, denominador)
    clarification = env.createObjective(
        "Orchestrator", "comparar 1/3 e 1/5 de pizzas iguais", "EC",
        parent=parent, target_concepts=[denominador], target_relations=[],
        kind="clarification", misconception=misconception,
    )

    env.markObjectiveFulfilled("Orchestrator", clarification)

    assert misconception.active is False


def test_first_objective_is_the_first_open_leaf_of_the_ec_branch(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    tree = env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))

    first = env.selectFirstObjective("Orchestrator")

    assert first is tree.children[0].children[0]


def test_next_kolb_phase_moves_to_the_next_open_sibling_and_fails_at_the_end(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    tree = env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))
    ec_branch = tree.children[0].children
    env.setCurrentObjective("Orchestrator", ec_branch[0])

    for expected in ec_branch[1:]:
        assert env.selectNextKolbPhase("Orchestrator") is expected

    with pytest.raises(ActionFailed):
        env.selectNextKolbPhase("Orchestrator")
