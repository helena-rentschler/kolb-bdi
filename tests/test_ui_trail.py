from cognitive_environment.mock_data import load_mock
from tests.conftest import percept_value
from ui.trail import LABEL_GAP, PHASE_COLORS, WIDTH, trail_from_tree


def tree(env):
    return percept_value(env, "objective_tree")


def current_id(env):
    return percept_value(env, "current_goal_id")


def test_no_trail_before_the_learning_intent(env):
    assert trail_from_tree(tree(env), None) is None


def test_the_trail_is_the_whole_tree_under_the_main_objective(fracoes):
    """A trilha é uma árvore (ramos com os 4 filhos), não uma fila de pílulas de um nível só."""
    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    assert trail.main_objective == "Entender e operar com frações"
    assert len(trail.branches) == 4
    first = trail.branches[0]
    assert first.text == "Viver a divisão de um todo em partes iguais"
    assert [node.phase for node in first.children] == ["EC", "OR", "CA", "EA"]
    assert first.children[0].text.startswith("Dividir uma pizza em 4 partes iguais")
    assert first.children[0].phase_name == "Experiência Concreta"
    assert all(len(branch.children) == 4 for branch in trail.branches)


def test_the_current_objective_and_its_branch_are_marked(fracoes):
    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    first = trail.branches[0]
    assert first.current is False and first.has_current is True
    assert [node.current for node in first.children] == [True, False, False, False]
    assert not any(branch.has_current for branch in trail.branches[1:])


def test_fulfilled_and_skipped_objectives_keep_their_status(fracoes):
    first = current_id(fracoes)
    fracoes.markObjectiveFulfilled("Orchestrator", first)
    second = fracoes.selectNextKolbPhase("Orchestrator")
    fracoes.markObjectiveSkipped("Orchestrator", second)
    fracoes.selectNextKolbPhase("Orchestrator")

    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    children = trail.branches[0].children
    assert [node.status for node in children] == ["fulfilled", "skipped", "open", "open"]
    assert [node.current for node in children] == [False, False, True, False]


def test_a_clarification_subobjective_is_a_child_of_the_objective_it_came_from(fracoes):
    objective = percept_value(fracoes, "current_goal")
    message = fracoes.createMessage("Communicator", "o 4 é quantas fatias comi", "User")
    misconception = fracoes.createMisconception(
        "Tracker",
        {"description": "confunde numerador e denominador", "importance": 0.8,
         "messages": [message.id], "target_concepts": ["c2", "c3"]},
    )
    clarification = fracoes.createObjective(
        "Orchestrator", "Esclarecer: confunde numerador e denominador", "EC",
        parent=objective, target_concepts=objective.target_concepts, target_relations=[],
        kind="clarification", misconception=misconception,
    )
    fracoes.setCurrentObjective("Orchestrator", clarification)

    trail = trail_from_tree(tree(fracoes), current_id(fracoes))

    first = trail.branches[0].children[0]
    assert first.current is False
    assert first.has_current is True
    [sub] = first.children
    assert sub.id == clarification.id
    assert sub.kind_name == "esclarecimento"
    assert sub.text == "confunde numerador e denominador"
    assert sub.current is True
    assert first.kind_name is None
    assert all(not node.children for node in trail.branches[0].children[1:])


def test_without_a_current_objective_nothing_is_marked(env):
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))

    trail = trail_from_tree(tree(env), None)

    assert trail.main_objective == "Entender e operar com frações"
    assert not any(branch.has_current for branch in trail.branches)


def _chart(env):
    from ui.trail import trail_chart
    options = trail_chart(trail_from_tree(tree(env), current_id(env)))
    [series] = options["series"]
    assert series["type"] == "graph"
    return {n["id"]: n for n in series["data"]}, series["links"]


def test_the_trail_chart_links_the_main_objective_to_branches_and_the_open_branch_to_its_phases(fracoes):
    """Com ligações pai → filho a hierarquia fica visível (a lista indentada confundia)."""
    nodes, links = _chart(fracoes)
    t = tree(fracoes)
    branches = [b.id for b in t.children]
    leaves = [leaf.id for leaf in t.children[0].children]

    assert set(nodes) == {"root", *branches, *leaves}
    parents = {(link["source"], link["target"]) for link in links if link["kind"] == "parent"}
    assert {("root", b) for b in branches} | {(branches[0], leaf) for leaf in leaves} == parents


def test_the_phases_of_the_open_branch_are_linked_as_a_kolb_cycle(fracoes):
    nodes, links = _chart(fracoes)
    leaves = [leaf.id for leaf in tree(fracoes).children[0].children]

    cycle = [(link["source"], link["target"]) for link in links if link["kind"] == "cycle"]
    assert cycle == list(zip(leaves, leaves[1:]))
    assert [nodes[leaf]["name"][:2] for leaf in leaves] == ["EC", "OR", "CA", "EA"]


def test_every_node_shows_its_kolb_phase_including_the_branches(fracoes):
    """"A água que some da roupa": não dava para saber a fase do ramo, só a dos filhos."""
    nodes, _ = _chart(fracoes)
    branch = tree(fracoes).children[0]

    assert nodes[branch.id]["name"].startswith(f"{branch.kolb_phase} · ")
    assert nodes[branch.id]["itemStyle"]["borderColor"] == PHASE_COLORS[branch.kolb_phase][1]


def test_the_current_objective_is_highlighted_and_the_full_text_goes_to_the_tooltip(fracoes):
    nodes, _ = _chart(fracoes)
    first = nodes[current_id(fracoes)]

    assert first["label"]["fontWeight"] == "bold"
    assert first["symbolSize"] > nodes["root"]["symbolSize"] - 100  # existe e é desenhado
    assert "Dividir uma pizza em 4 partes iguais" in first["hint"]
    assert "Experiência Concreta" in first["hint"]


def test_a_session_subobjective_hangs_below_the_phase_it_came_from(fracoes):
    objective = percept_value(fracoes, "current_goal")
    message = fracoes.createMessage("Communicator", "o 4 é quantas fatias comi", "User")
    misconception = fracoes.createMisconception(
        "Tracker",
        {"description": "confunde numerador e denominador", "importance": 0.8,
         "messages": [message.id], "target_concepts": ["c2", "c3"]},
    )
    sub = fracoes.createObjective(
        "Orchestrator", "Esclarecer: confunde numerador e denominador", "EC",
        parent=objective, target_concepts=objective.target_concepts, target_relations=[],
        kind="clarification", misconception=misconception,
    )

    nodes, links = _chart(fracoes)

    assert ("parent", objective.id, sub.id) in {(l["kind"], l["source"], l["target"]) for l in links}
    assert nodes[sub.id]["y"] > nodes[objective.id]["y"]
    assert "esclarecimento" in nodes[sub.id]["name"]


def _clarify(env, objective, description):
    message = env.createMessage("Communicator", "acho que é 4/3", "User")
    misconception = env.createMisconception(
        "Tracker",
        {"description": description, "importance": 0.8, "messages": [message.id], "target_concepts": ["c2"]},
    )
    return env.createObjective(
        "Orchestrator", f"Esclarecer: {description}", objective.kolb_phase,
        parent=objective, target_concepts=objective.target_concepts, target_relations=[],
        kind="clarification", misconception=misconception,
    )


def test_subobjectives_of_different_phases_do_not_overlap(fracoes):
    """Teste 3 do roteiro: o equívoco repetido no OR abriu outro esclarecimento, e os dois
    (um sob o EC, outro sob o OR) caíam no mesmo ponto da linha, com os rótulos sobrepostos."""
    ec, or_, *_ = tree(fracoes).children[0].children
    first = _clarify(fracoes, ec, "acha que o número de pedaços vai em cima")
    second = _clarify(fracoes, or_, "acha que o número de pedaços vai em cima")

    nodes, _ = _chart(fracoes)

    a, b = nodes[first.id], nodes[second.id]
    assert a["y"] == b["y"]
    assert b["x"] - a["x"] >= LABEL_GAP
    # Cada um fica perto do seu pai, não espalhado pela linha inteira.
    assert abs(a["x"] - nodes[ec.id]["x"]) < abs(a["x"] - nodes[or_.id]["x"])
    assert abs(b["x"] - nodes[or_.id]["x"]) < abs(b["x"] - nodes[ec.id]["x"])


def test_many_subobjectives_in_one_row_stay_inside_the_chart_without_overlapping(fracoes):
    leaves = tree(fracoes).children[0].children
    subs = [
        fracoes.createObjective("Orchestrator", f"reforço {phase}", phase, parent=leaf,
                                target_concepts=leaf.target_concepts, target_relations=[], kind="reinforcement")
        for leaf in leaves[:2]
        for phase in ("EC", "OR", "CA")
    ]

    nodes, _ = _chart(fracoes)

    xs = [nodes[sub.id]["x"] for sub in subs]
    assert xs == sorted(xs)
    assert all(b - a >= LABEL_GAP - 1e-9 for a, b in zip(xs, xs[1:]))
    assert 0 <= xs[0] and xs[-1] <= WIDTH


def test_reinforcement_subobjectives_are_linked_as_their_own_kolb_cycle(fracoes):
    leaf = percept_value(fracoes, "current_goal")
    ec, ca = (
        fracoes.createObjective("Orchestrator", f"reforço {phase}", phase, parent=leaf,
                                target_concepts=leaf.target_concepts, target_relations=[], kind="reinforcement")
        for phase in ("EC", "CA")
    )

    nodes, links = _chart(fracoes)

    assert (ec.id, ca.id) in {(l["source"], l["target"]) for l in links if l["kind"] == "cycle"}
    assert "reforço" in nodes[ec.id]["name"]
