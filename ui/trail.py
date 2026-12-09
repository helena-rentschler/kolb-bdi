"""Trilha de objetivos: a árvore inteira que a tela desenha, do objetivo principal às folhas."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

from cognitive_environment.ObjectiveTree import KolbPhase, Objective, ObjectiveStatus, ObjectiveTree
from llm.compose import CLARIFICATION_PREFIX

PHASE_NAMES = {
    "EC": "Experiência Concreta",
    "OR": "Observação Reflexiva",
    "CA": "Conceitualização Abstrata",
    "EA": "Experimentação Ativa",
}

PHASE_COLORS = {
    # fase: (fundo, texto e contorno)
    "EC": ("#FAECE7", "#712B13"),
    "OR": ("#E1F5EE", "#085041"),
    "CA": ("#EEEDFE", "#3C3489"),
    "EA": ("#FBEAF0", "#72243E"),
}

KIND_NAMES = {
    "clarification": "esclarecimento",
    "reinforcement": "reforço",
    "load_relief": "alívio de carga",
}


@dataclass(frozen=True)
class Node:
    id: str
    text: str
    phase: KolbPhase
    phase_name: str
    status: ObjectiveStatus
    current: bool
    has_current: bool
    """O objetivo atual é este nó ou está abaixo dele."""
    kind_name: str | None
    """Tipo do subobjetivo criado na sessão; None nos objetivos da árvore inicial."""
    children: tuple[Node, ...]


@dataclass(frozen=True)
class Trail:
    main_objective: str
    branches: tuple[Node, ...]
    """Os objetivos do primeiro nível (os ramos), cada um com a sua subárvore."""


def trail_from_tree(tree: ObjectiveTree, current_id: str | None) -> Trail | None:
    """A árvore inteira, com o objetivo atual marcado.

    None enquanto a árvore está vazia (antes da intenção de aprendizagem).
    """
    if not tree.children:
        return None
    return Trail(
        main_objective=tree.main_objective,
        branches=tuple(_node(o, current_id) for o in tree.children),
    )


def find_objective(tree: ObjectiveTree, objective_id: str | None) -> Objective | None:
    """O objetivo com esse id, ou None se não há id ou ele não está na árvore."""
    if objective_id is None:
        return None
    try:
        return tree.get(objective_id)
    except KeyError:
        return None


def _node(objective: Objective, current_id: str | None) -> Node:
    children = tuple(_node(child, current_id) for child in objective.children)
    current = objective.id == current_id
    return Node(
        id=objective.id,
        # O tipo já aparece no rótulo: "esclarecimento: Esclarecer: ..." repetia.
        text=objective.description.removeprefix(CLARIFICATION_PREFIX),
        phase=objective.kolb_phase,
        phase_name=PHASE_NAMES[objective.kolb_phase],
        status=objective.status,
        current=current,
        has_current=current or any(child.has_current for child in children),
        kind_name=KIND_NAMES.get(objective.kind),
        children=children,
    )


STATUS_MARKS = {"fulfilled": "✓ ", "skipped": "↷ "}
LABEL_CHARS = 60
"""O rótulo do nó é cortado aqui; o texto inteiro fica na dica."""
ROOT_COLOR = "#5F5D56"
LINK_COLOR = "#CFCBC0"
ROW_HEIGHT = 100
WIDTH = 1000.0
"""Largura do gráfico (unidades do próprio gráfico; o echarts ajusta à tela)."""
"""Distância vertical entre os níveis (unidades do próprio gráfico)."""


def trail_chart(trail: Trail | None) -> dict[str, Any] | None:
    """Opções de um ui.echart com a trilha como grafo: objetivo principal → ramos → fases.

    Cada nó diz a sua fase de Kolb (os ramos também) e tem a cor dela. Os filhos aparecem
    só no ramo do objetivo atual (o primeiro, antes de haver um atual), ligados pelo ciclo
    EC → OR → CA → EA; os subobjetivos da sessão ficam abaixo da fase de onde saíram.
    """
    if trail is None:
        return None
    width = WIDTH
    nodes: list[dict[str, Any]] = [{
        "id": "root", "name": trail.main_objective, "x": width / 2, "y": 0,
        "hint": escape(trail.main_objective), "symbolSize": 14,
        "itemStyle": {"color": ROOT_COLOR, "borderColor": ROOT_COLOR},
        "label": {"position": "top", "fontSize": 13, "fontWeight": "bold", "color": ROOT_COLOR, "width": 400},
    }]
    links: list[dict[str, Any]] = []

    nothing_current = not any(branch.has_current for branch in trail.branches)
    for index, branch in enumerate(trail.branches):
        x = width * (index + 0.5) / len(trail.branches)
        opened = branch.has_current or (nothing_current and index == 0)
        hidden = "" if opened else f" ({len(branch.children)} fases)"
        nodes.append(_graph_node(branch, x, ROW_HEIGHT, suffix=hidden))
        links.append(_parent_link("root", branch.id))
        if opened:
            _add_children(branch, nodes, links, left=0.0, right=width, row=2)

    return {
        "tooltip": {"trigger": "item", ":formatter": "p => p.data.hint"},
        "series": [{
            "type": "graph",
            "layout": "none",
            "roam": True,
            "top": 46, "bottom": 64, "left": 70, "right": 70,
            "label": {"show": True, "position": "bottom", "width": 150, "overflow": "break",
                      "lineHeight": 14, "fontFamily": "Nunito, sans-serif", "fontSize": 11},
            "edgeSymbol": ["none", "arrow"],
            "edgeSymbolSize": 7,
            "data": nodes,
            "links": links,
        }],
    }


def _add_children(parent: Node, nodes: list, links: list, *, left: float, right: float, row: int) -> None:
    children = parent.children
    step = (right - left) / len(children)
    for index, child in enumerate(children):
        x = left + step * (index + 0.5)
        nodes.append(_graph_node(child, x, row * ROW_HEIGHT))
        links.append(_parent_link(parent.id, child.id))
        if child.children:
            # Só o ramo atual está aberto e quase sempre um objetivo dele tem subobjetivos: a
            # linha de baixo usa a largura inteira, senão os rótulos se sobrepõem.
            _add_children(child, nodes, links, left=0.0, right=WIDTH, row=row + 1)
    # As fases da árvore e as de um reforço formam cada uma o seu ciclo; o esclarecimento não.
    for kind in (None, KIND_NAMES["reinforcement"]):
        cycle = [child for child in children if child.kind_name == kind]
        links.extend(_cycle_links(cycle))


def _cycle_links(cycle: list[Node]) -> list[dict[str, Any]]:
    links = []
    for a, b in zip(cycle, cycle[1:]):
        links.append({
            "source": a.id, "target": b.id, "kind": "cycle",
            "hint": f"{a.phase} → {b.phase}",
            "lineStyle": {"color": PHASE_COLORS[b.phase][1], "type": "dashed", "width": 1.5, "curveness": 0.25},
        })
    return links


def _parent_link(source: str, target: str) -> dict[str, Any]:
    return {"source": source, "target": target, "kind": "parent", "symbol": ["none", "none"],
            "hint": "", "lineStyle": {"color": LINK_COLOR, "width": 1.5}}


def _graph_node(node: Node, x: float, y: float, suffix: str = "") -> dict[str, Any]:
    background, color = PHASE_COLORS[node.phase]
    text = STATUS_MARKS.get(node.status, "") + (f"{node.kind_name}: " if node.kind_name else "") + node.text
    short = text if len(text) <= LABEL_CHARS else text[: LABEL_CHARS - 1].rstrip() + "…"
    return {
        "id": node.id,
        "name": f"{node.phase} · {short}{suffix}",
        "x": x, "y": y,
        "hint": f"<b>{node.phase} · {node.phase_name}</b><br>{escape(text)}",
        "symbolSize": 20 if node.current else 13,
        "itemStyle": {
            "color": color if node.status == "fulfilled" or node.current else background,
            "borderColor": color,
            "borderWidth": 2,
            "opacity": 0.45 if node.status == "skipped" else 1,
        },
        "label": {"color": color, "fontWeight": "bold" if node.current or node.has_current else "normal"},
    }
