"""Grafo de conhecimento: as opções do echarts a partir do KnowledgeGraph."""
from __future__ import annotations

from collections.abc import Iterable
from html import escape
from typing import Any

from cognitive_environment.KnowledgeGraph import Concept, KnowledgeGraph, Relation
from cognitive_environment.Misconception import Misconception
from cognitive_environment.ObjectiveTree import Objective
from cognitive_environment.constants import CONFIDENCE_MIN

from .trail import PHASE_COLORS

MASTERY_COLORS = ("#E4E2DC", "#3FA66B")
"""Cor do nó com domínio 0 (cinza-claro) e com domínio 1 (verde)."""

MISCONCEPTION_COLOR = "#F28C28"
BORDER_COLOR = "#B9B5AA"
LINK_COLOR = "#CFCBC0"
TEXT_COLOR = "#3B3A36"

MIN_SIZE, MAX_SIZE = 18, 46


def graph_from_knowledge(
    graph: KnowledgeGraph,
    current: Objective | None = None,
    misconceptions: Iterable[Misconception] = (),
) -> dict[str, Any] | None:
    """Opções de um ui.echart com layout de forças; None enquanto o grafo está vazio.

    Os valores numéricos saem arredondados, para que duas fotos iguais do
    ambiente produzam opções iguais (a interface só redesenha quando mudam).
    """
    if not graph.concepts:
        return None

    phase_color = PHASE_COLORS[current.kolb_phase][1] if current is not None else None
    current_concepts = {c.id for c in current.target_concepts} if current else set()
    current_relations = {r.id for r in current.target_relations} if current else set()
    with_misconception = {
        concept.id
        for misconception in misconceptions
        if misconception.active
        for concept in misconception.target_concepts
    }

    nodes = [
        _node(concept, phase_color if concept.id in current_concepts else None,
              concept.id in with_misconception)
        for concept in graph.concepts
    ]
    links = [
        _link(relation, phase_color if relation.id in current_relations else None)
        for relation in graph.relations
    ]
    return {
        "tooltip": {":formatter": "p => p.data.hint"},
        "series": [{
            "type": "graph",
            "layout": "force",
            "roam": True,
            "draggable": True,
            "force": {"repulsion": 260, "edgeLength": [70, 130], "gravity": 0.08},
            "label": {"show": True, "position": "bottom", "color": TEXT_COLOR,
                      "fontFamily": "Nunito, sans-serif", "fontSize": 13},
            "edgeSymbol": ["none", "arrow"],
            "edgeSymbolSize": 7,
            "data": nodes,
            "links": links,
        }],
    }


def short_label(label: str) -> str:
    """O texto antes dos dois-pontos: "numerador: quantas partes..." -> "numerador"."""
    return label.split(":", 1)[0].strip()


def mastery_color(mastery: float) -> str:
    """Interpola de cinza-claro (0) a verde (1)."""
    mastery = min(max(mastery, 0.0), 1.0)
    start, end = (_rgb(color) for color in MASTERY_COLORS)
    r, g, b = (round(a + (z - a) * mastery) for a, z in zip(start, end))
    return f"#{r:02X}{g:02X}{b:02X}"


def _node(concept: Concept, outline: str | None, misconception: bool) -> dict[str, Any]:
    mastery = round(concept.mastery, 2)
    label: dict[str, Any] = {}
    if misconception:
        label = {"formatter": "{b} {dot|●}", "rich": {"dot": {"color": MISCONCEPTION_COLOR}}}
    return {
        "id": concept.id,
        "name": short_label(concept.label),
        "hint": escape(concept.label),
        "mastery": mastery,
        "misconception": misconception,
        "symbolSize": round(MIN_SIZE + (MAX_SIZE - MIN_SIZE) * concept.importance),
        "itemStyle": {
            "color": mastery_color(mastery),
            "borderColor": outline or BORDER_COLOR,
            "borderWidth": 3 if outline else 1.5,
            "borderType": "dashed" if concept.confidence < CONFIDENCE_MIN else "solid",
        },
        "label": label,
    }


def _link(relation: Relation, outline: str | None) -> dict[str, Any]:
    return {
        "id": relation.id,
        "source": relation.concept_a.id,
        "target": relation.concept_b.id,
        "hint": escape(relation.type.replace("_", " ")),
        "lineStyle": {"color": outline or LINK_COLOR, "width": 2.5 if outline else 1.5},
    }


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
