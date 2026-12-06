import pytest

from cognitive_environment.KnowledgeGraph import Concept
from cognitive_environment.Message import Message
from cognitive_environment.Misconception import Misconception
from cognitive_environment.ObjectiveTree import ObjectiveTree

DENOMINADOR = Concept("c1", "denominador")


def _tree_with_four_phases() -> ObjectiveTree:
    tree = ObjectiveTree("Entender frações")
    for phase in ("EC", "OR", "CA", "EA"):
        tree.add_subobjective(f"objetivo {phase}", phase, target_concepts=[DENOMINADOR], target_relations=[])
    return tree


def test_new_objectives_are_open_and_normal():
    objective = _tree_with_four_phases().children[0]
    assert (objective.status, objective.kind, objective.parent) == ("open", "normal", None)


def test_an_objective_may_target_only_concepts():
    tree = ObjectiveTree("x")
    objective = tree.add_subobjective("só conceito", "EC", target_concepts=[DENOMINADOR], target_relations=[])
    assert objective.targets == (DENOMINADOR,)


def test_an_objective_needs_at_least_one_target():
    with pytest.raises(ValueError):
        ObjectiveTree("x").add_subobjective("vazio", "EC", target_concepts=[], target_relations=[])


def test_children_know_their_parent_and_depth():
    parent = _tree_with_four_phases().children[0]
    child = parent.add_subobjective("filho", "OR", target_concepts=[DENOMINADOR], target_relations=[])
    assert (child.parent, child.depth) == (parent, 2)


def test_depth_cannot_pass_max_depth():
    objective = _tree_with_four_phases().children[0]
    for _ in range(3):
        objective = objective.add_subobjective("mais fundo", "EC", target_concepts=[DENOMINADOR], target_relations=[])
    assert objective.depth == 4
    with pytest.raises(ValueError):
        objective.add_subobjective("fundo demais", "EC", target_concepts=[DENOMINADOR], target_relations=[])


def test_clarification_subobjective_requires_its_misconception():
    parent = _tree_with_four_phases().children[0]
    with pytest.raises(ValueError):
        parent.add_subobjective("esclarecer", "EC", target_concepts=[DENOMINADOR], target_relations=[], kind="clarification")

    misconception = Misconception("denominador maior é fração maior", 0.8, [Message(1, "User", "1/5 é maior")])
    child = parent.add_subobjective(
        "esclarecer", "EC", target_concepts=[DENOMINADOR], target_relations=[],
        kind="clarification", misconception=misconception,
    )
    assert child.misconception is misconception


def test_next_open_sibling_skips_closed_objectives():
    tree = _tree_with_four_phases()
    ec, or_, ca, ea = tree.children
    or_.status = "fulfilled"

    assert tree.next_open_sibling(ec) is ca
    assert tree.next_open_sibling(ea) is None
