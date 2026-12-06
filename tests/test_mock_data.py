from cognitive_environment.mock_data import load_mock

from tests.conftest import percept_value


def _load_bubble_sort(env):
    env.loadKnowledgeGraph("Tracker", load_mock("bubble_sort", "knowledge_graph"))
    return env.loadObjectiveTree("Orchestrator", load_mock("bubble_sort", "objective_tree"))


def test_bubble_sort_graph_loads_with_zero_mastery_and_confidence(env):
    env.loadKnowledgeGraph("Tracker", load_mock("bubble_sort", "knowledge_graph"))

    graph = percept_value(env, "knowledge_graph")

    assert len(graph.concepts) == 8 and len(graph.relations) == 8
    assert all(t.mastery == 0.0 and t.confidence == 0.0 for t in (*graph.concepts, *graph.relations))
    assert percept_value(env, "knowledge_graph_ready") is True


def test_bubble_sort_tree_has_four_phases_with_four_children_each(env):
    tree = _load_bubble_sort(env)

    assert [o.kolb_phase for o in tree.children] == ["EC", "OR", "CA", "EA"]
    for objective in tree.children:
        assert [c.kolb_phase for c in objective.children] == ["EC", "OR", "CA", "EA"]
        assert all(c.depth == 2 and c.parent is objective for c in objective.children)


def test_tree_targets_are_the_graph_objects(env):
    tree = _load_bubble_sort(env)
    graph = percept_value(env, "knowledge_graph")

    first = tree.children[0].children[0]

    assert first.target_concepts[0] is graph.get_concept("c2")
