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


def test_next_kolb_phase_moves_to_the_next_open_sibling(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    tree = env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))
    ec_branch = tree.children[0].children
    env.setCurrentObjective("Orchestrator", ec_branch[0])

    for expected in ec_branch[1:]:
        assert env.selectNextKolbPhase("Orchestrator") is expected


def test_after_the_last_phase_of_a_branch_comes_the_first_leaf_of_the_next_branch(env):
    """Sessão 2026-12-08_191408: o aluno fechou o ramo 1 e o tutor ficou em silêncio."""
    tree = _loaded_tree(env)
    first_branch, second_branch = tree.children[0], tree.children[1]
    for leaf in first_branch.children:
        env.setCurrentObjective("Orchestrator", leaf)
        env.markObjectiveFulfilled("Orchestrator", leaf)

    assert env.selectNextKolbPhase("Orchestrator") is second_branch.children[0]
    assert first_branch.status == "fulfilled"


def test_after_the_last_branch_there_is_no_next_phase(env):
    tree = _loaded_tree(env)
    leaves = [leaf for branch in tree.children for leaf in branch.children]
    for leaf in leaves:
        env.setCurrentObjective("Orchestrator", leaf)
        env.markObjectiveFulfilled("Orchestrator", leaf)

    with pytest.raises(ActionFailed):
        env.selectNextKolbPhase("Orchestrator")


def _all_objectives(owner):
    for child in owner.children:
        yield child
        yield from _all_objectives(child)


def _loaded_tree(env):
    from cognitive_environment.mock_data import load_mock
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    return env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))


def test_loaded_objectives_have_unique_ids_stable_between_runs(env):
    from cognitive_environment.CognitiveEnvironment import CognitiveEnvironment
    ids = [o.id for o in _all_objectives(_loaded_tree(env))]
    other = CognitiveEnvironment("test_env_ids", user_id="outro")
    other_ids = [o.id for o in _all_objectives(_loaded_tree(other))]

    assert len(ids) == len(set(ids)) > 0
    assert ids == other_ids


def test_session_subobjectives_get_new_ids(env):
    tree = _loaded_tree(env)
    before = {o.id for o in _all_objectives(tree)}
    parent = tree.children[0].children[0]

    created = [
        env.createObjective("Orchestrator", f"reforço {i}", "EC", parent=parent,
                            target_concepts=parent.target_concepts, target_relations=[],
                            kind="reinforcement")
        for i in range(2)
    ]

    new_ids = [o.id for o in created]
    assert len(set(new_ids)) == 2 and not set(new_ids) & before
    assert tree.get(new_ids[0]) is created[0]


def test_current_objective_id_is_a_percept(env):
    tree = _loaded_tree(env)
    objective = tree.children[0].children[1]

    env.setCurrentObjective("Orchestrator", objective)

    assert percept_value(env, "current_goal_id") == objective.id
    other = tree.children[0].children[2]
    env.setCurrentObjective("Orchestrator", other.id)
    assert percept_value(env, "current_goal") is other
    assert percept_value(env, "current_goal_id") == other.id


def test_fulfilling_and_skipping_accept_the_objective_id(env):
    tree = _loaded_tree(env)
    first, second = tree.children[0].children[:2]

    env.markObjectiveFulfilled("Orchestrator", first.id)
    env.markObjectiveSkipped("Orchestrator", second.id)

    assert (first.status, second.status) == ("fulfilled", "skipped")
    with pytest.raises(KeyError):
        env.markObjectiveSkipped("Orchestrator", "o9999")


def test_returning_from_a_clarification_goes_back_to_the_open_parent(env, denominador):
    message = env.createMessage("Communicator", "denominador maior é fração maior", "User")
    misconception = env.createMisconception(
        "Tracker",
        {"description": "denominador maior é fração maior", "importance": 0.8, "messages": [message.id],
         "target_concepts": ["c1"]},
    )
    assert percept_value(env, "misconception_to_review") == message.id
    parent = _objective(env, denominador)
    clarification = env.createObjective(
        "Orchestrator", "comparar 1/3 e 1/5", "EC", parent=parent,
        target_concepts=[denominador], target_relations=[],
        kind="clarification", misconception=misconception,
    )
    env.setCurrentObjective("Orchestrator", clarification)
    assert percept_value(env, "current_goal_kind") == "clarification"

    env.markObjectiveSkipped("Orchestrator", clarification)

    assert env.returnToParentObjective("Orchestrator") is parent
    assert percept_value(env, "current_goal_kind") == "normal"
    with pytest.raises(ActionFailed):
        env.returnToParentObjective("Orchestrator")


def test_after_the_last_reinforcement_the_session_returns_to_the_objective_it_came_from(env):
    tree = _loaded_tree(env)
    leaf = tree.children[0].children[0]
    first, second = (
        env.createObjective("Orchestrator", f"reforço {phase}", phase, parent=leaf,
                            target_concepts=leaf.target_concepts, target_relations=[], kind="reinforcement")
        for phase in ("EC", "CA")
    )
    env.setCurrentObjective("Orchestrator", first)
    env.markObjectiveFulfilled("Orchestrator", first)

    assert env.selectNextKolbPhase("Orchestrator") is second
    env.markObjectiveFulfilled("Orchestrator", second)
    assert env.selectNextKolbPhase("Orchestrator") is leaf
    assert leaf.status == "open"
