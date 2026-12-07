import pytest

from tests.conftest import percept_value
from ui.graph_view import MASTERY_COLORS, MISCONCEPTION_COLOR, graph_from_knowledge
from ui.trail import PHASE_COLORS


def draw(env):
    current = percept_value(env, "current_goal")
    return graph_from_knowledge(
        percept_value(env, "knowledge_graph"), current, percept_value(env, "misconceptions")
    )


def nodes(options):
    return {node["id"]: node for node in options["series"][0]["data"]}


def links(options):
    return {link["id"]: link for link in options["series"][0]["links"]}


def test_no_graph_before_the_tracker_builds_it(env):
    assert graph_from_knowledge(percept_value(env, "knowledge_graph")) is None


def test_one_node_per_concept_and_one_link_per_relation(fracoes):
    options = draw(fracoes)
    series = options["series"][0]

    assert series["type"] == "graph"
    assert series["layout"] == "force"
    assert series["draggable"] is True
    assert len(nodes(options)) == 8
    assert len(links(options)) == 8
    assert links(options)["r1"]["source"] == "c2"
    assert links(options)["r1"]["target"] == "c3"


def test_short_label_and_full_label_in_the_tooltip(fracoes):
    numerador = nodes(draw(fracoes))["c2"]

    assert numerador["name"] == "numerador"
    assert numerador["hint"] == "numerador: quantas partes foram tomadas"


def test_relation_type_in_the_tooltip_without_underscores(fracoes):
    assert links(draw(fracoes))["r1"]["hint"] == "conta partes de"


def test_size_follows_importance(fracoes):
    graph = nodes(draw(fracoes))

    assert graph["c1"]["symbolSize"] > graph["c5"]["symbolSize"]  # 0.9 > 0.6


def test_new_concepts_are_light_gray_and_dashed(fracoes):
    numerador = nodes(draw(fracoes))["c2"]

    assert numerador["itemStyle"]["color"] == MASTERY_COLORS[0]
    assert numerador["itemStyle"]["borderType"] == "dashed"


def test_fulfilled_objectives_turn_the_concept_green_and_solid(fracoes):
    # Cada objetivo cumprido sobe domínio e confiança de c2 e c3.
    for _ in range(3):
        objective = percept_value(fracoes, "current_goal")
        fracoes.markObjectiveFulfilled("Orchestrator", objective)
        fracoes.selectNextKolbPhase("Orchestrator")

    graph = nodes(draw(fracoes))

    assert graph["c2"]["itemStyle"]["color"] != MASTERY_COLORS[0]
    assert graph["c2"]["itemStyle"]["borderType"] == "solid"
    assert graph["c2"]["mastery"] == pytest.approx(0.66, abs=0.01)
    assert graph["c8"]["itemStyle"]["color"] == MASTERY_COLORS[0]


def test_full_mastery_is_green(env):
    env.createConcept("Tracker", {"id": "c1", "label": "fração", "mastery": 1.0, "confidence": 1.0})

    node = nodes(graph_from_knowledge(percept_value(env, "knowledge_graph")))["c1"]

    assert node["itemStyle"]["color"] == MASTERY_COLORS[1]


def test_current_objective_targets_get_the_phase_outline(fracoes):
    # Objetivo atual: a pizza (EC); conceitos e relações do objetivo: c2, c3 e r1.
    options = draw(fracoes)
    phase_color = PHASE_COLORS["EC"][1]

    assert nodes(options)["c2"]["itemStyle"]["borderColor"] == phase_color
    assert nodes(options)["c3"]["itemStyle"]["borderColor"] == phase_color
    assert nodes(options)["c8"]["itemStyle"]["borderColor"] != phase_color
    assert links(options)["r1"]["lineStyle"]["color"] == phase_color
    assert links(options)["r7"]["lineStyle"]["color"] != phase_color


def test_active_misconception_puts_an_orange_dot_on_its_concepts(fracoes):
    message = fracoes.createMessage("Communicator", "1/2 + 1/3 = 2/5", "User")
    misconception = fracoes.createMisconception(
        "Tracker",
        {"description": "soma numeradores e denominadores", "importance": 0.8,
         "messages": [message.id], "target_concepts": ["c8"]},
    )

    graph = nodes(draw(fracoes))
    assert graph["c8"]["misconception"] is True
    assert MISCONCEPTION_COLOR in str(graph["c8"]["label"])
    assert graph["c2"]["misconception"] is False

    c8 = percept_value(fracoes, "knowledge_graph").get_concept("c8")
    clarification = fracoes.createObjective(
        "Orchestrator", "Somar 1/2 e 1/3 de pizza com desenho", "EC",
        parent=percept_value(fracoes, "current_goal"), target_concepts=[c8], target_relations=[],
        kind="clarification", misconception=misconception,
    )
    fracoes.markObjectiveFulfilled("Orchestrator", clarification)

    assert nodes(draw(fracoes))["c8"]["misconception"] is False
