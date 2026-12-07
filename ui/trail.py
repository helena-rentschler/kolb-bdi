"""Trilha de objetivos: o que o topo da tela desenha a partir da árvore."""
from __future__ import annotations

from dataclasses import dataclass

from cognitive_environment.ObjectiveTree import KolbPhase, Objective, ObjectiveStatus, ObjectiveTree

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
class Pill:
    id: str
    text: str
    phase: KolbPhase
    phase_name: str
    status: ObjectiveStatus
    current: bool
    has_current: bool
    """O objetivo atual é esta pílula ou um dos galhos dela."""
    kind_name: str | None
    """Tipo do subobjetivo criado na sessão; None nos objetivos da árvore inicial."""
    branches: tuple[Pill, ...]


@dataclass(frozen=True)
class Trail:
    parent: str
    """O objetivo pai do nível mostrado (o objetivo principal no primeiro nível)."""
    pills: tuple[Pill, ...]


def trail_from_tree(tree: ObjectiveTree, current_id: str | None) -> Trail | None:
    """O nível do objetivo atual, com o pai e os galhos criados na sessão.

    None enquanto a árvore está vazia (antes da intenção de aprendizagem).
    Sem objetivo atual, mostra o primeiro nível.
    """
    if not tree.children:
        return None

    current = find_objective(tree, current_id)
    anchor = _anchor(current) if current is not None else None
    if anchor is None or anchor.parent is None:
        parent, level = tree.main_objective, tree.children
    else:
        parent, level = anchor.parent.description, anchor.parent.children

    pills = tuple(_pill(o, current_id) for o in level if o.kind == "normal")
    return Trail(parent=parent, pills=pills)


def find_objective(tree: ObjectiveTree, objective_id: str | None) -> Objective | None:
    """O objetivo com esse id, ou None se não há id ou ele não está na árvore."""
    if objective_id is None:
        return None
    try:
        return tree.get(objective_id)
    except KeyError:
        return None


def _anchor(objective: Objective) -> Objective:
    """Sobe pelos subobjetivos criados na sessão até o objetivo da árvore inicial."""
    while objective.kind != "normal" and objective.parent is not None:
        objective = objective.parent
    return objective


def _pill(objective: Objective, current_id: str | None) -> Pill:
    branches = tuple(
        _pill(child, current_id) for child in objective.children if child.kind != "normal"
    )
    current = objective.id == current_id
    return Pill(
        id=objective.id,
        text=objective.description,
        phase=objective.kolb_phase,
        phase_name=PHASE_NAMES[objective.kolb_phase],
        status=objective.status,
        current=current,
        has_current=current or any(branch.has_current for branch in branches),
        kind_name=KIND_NAMES.get(objective.kind),
        branches=branches,
    )
