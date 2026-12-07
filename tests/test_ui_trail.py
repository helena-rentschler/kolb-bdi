from cognitive_environment.mock_data import load_mock
from tests.conftest import percept_value
from ui.trail import trail_from_tree


def tree(env):
    return percept_value(env, "objective_tree")


def current_id(env):
    return percept_value(env, "current_goal_id")


def test_no_trail_before_the_learning_intent(env):
    assert trail_from_tree(tree(env), None) is None


def test_first_objective_shows_its_siblings_and_parent(fracoes):
    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    assert trail.parent == "Viver a divisão de um todo em partes iguais"
    assert [pill.phase for pill in trail.pills] == ["EC", "OR", "CA", "EA"]
    assert trail.pills[0].text.startswith("Dividir uma pizza em 4 partes iguais")
    assert [pill.current for pill in trail.pills] == [True, False, False, False]
    assert all(pill.status == "open" for pill in trail.pills)
    assert trail.pills[0].phase_name == "Experiência Concreta"


def test_fulfilled_and_skipped_objectives_keep_their_status(fracoes):
    first = current_id(fracoes)
    fracoes.markObjectiveFulfilled("Orchestrator", first)
    second = fracoes.selectNextKolbPhase("Orchestrator")
    fracoes.markObjectiveSkipped("Orchestrator", second)
    fracoes.selectNextKolbPhase("Orchestrator")

    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    assert [pill.status for pill in trail.pills] == ["fulfilled", "skipped", "open", "open"]
    assert [pill.current for pill in trail.pills] == [False, False, True, False]


def test_clarification_subobjective_is_a_branch_of_the_pill_it_came_from(fracoes):
    objective = percept_value(fracoes, "current_goal")
    message = fracoes.createMessage("Communicator", "o 4 é quantas fatias comi", "User")
    misconception = fracoes.createMisconception(
        "Tracker",
        {"description": "confunde numerador e denominador", "importance": 0.8,
         "messages": [message.id], "target_concepts": ["c2", "c3"]},
    )
    clarification = fracoes.createObjective(
        "Orchestrator", "Contar de novo as fatias comidas e as fatias da pizza", "EC",
        parent=objective, target_concepts=objective.target_concepts, target_relations=[],
        kind="clarification", misconception=misconception,
    )
    fracoes.setCurrentObjective("Orchestrator", clarification)

    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    assert trail.parent == "Viver a divisão de um todo em partes iguais"
    assert len(trail.pills) == 4
    first = trail.pills[0]
    assert first.current is False
    assert first.has_current is True
    [branch] = first.branches
    assert branch.id == clarification.id
    assert branch.kind_name == "esclarecimento"
    assert branch.current is True
    assert all(not pill.branches for pill in trail.pills[1:])


def test_top_level_is_shown_until_there_is_a_current_objective(env):
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))

    trail = trail_from_tree(tree(env), None)

    assert trail.parent == "Entender e operar com frações"
    assert [pill.phase for pill in trail.pills] == ["EC", "OR", "CA", "EA"]
    assert not any(pill.current for pill in trail.pills)
