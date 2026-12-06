from __future__ import annotations
from .KnowledgeGraph import Concept, Relation
from .constants import MAX_DEPTH
from collections.abc import Iterable, Iterator
from itertools import count
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .Misconception import Misconception

KolbPhase = Literal["EC", "OR", "CA", "EA"]

ObjectiveStatus = Literal["open", "fulfilled", "skipped"]
"""open: ainda não encerrado. fulfilled: Objetivo cumprido. skipped: Objetivo pulado."""

ObjectiveKind = Literal["normal", "clarification", "reinforcement", "load_relief"]
"""normal: veio da árvore inicial. Os demais são criados durante a sessão:
Subobjetivo de esclarecimento, de reforço e de alívio de carga."""

KOLB_PHASES: tuple[KolbPhase, ...] = ("EC", "OR", "CA", "EA")
OBJECTIVE_KINDS: tuple[ObjectiveKind, ...] = (
    "normal", "clarification", "reinforcement", "load_relief",
)


class Objective:
    def __init__(
        self,
        description: str,
        kolb_phase: KolbPhase,
        depth: int,
        *,
        target_concepts: Iterable[Concept],
        target_relations: Iterable[Relation],
        kind: ObjectiveKind = "normal",
        parent: Objective | None = None,
        misconception: Misconception | None = None,
        id_source: Iterator[int] | None = None,
    ) -> None:
        if kolb_phase not in KOLB_PHASES:
            raise ValueError(f"Fase de Kolb inválida: {kolb_phase}")
        if kind not in OBJECTIVE_KINDS:
            raise ValueError(f"Tipo de objetivo inválido: {kind}")
        if depth > MAX_DEPTH:
            raise ValueError(
                f"Profundidade {depth} passa da profundidade máxima ({MAX_DEPTH})."
            )
        if kind == "clarification" and misconception is None:
            raise ValueError("Um Subobjetivo de esclarecimento precisa do seu equívoco.")

        self._id_source = id_source if id_source is not None else count(1)
        self.id = f"o{next(self._id_source)}"
        """Identificador estável do objetivo: único na árvore, nunca reaproveitado."""
        self.description = description
        self.kolb_phase = kolb_phase
        self.kind = kind
        self.status: ObjectiveStatus = "open"
        self.misconception = misconception
        self._depth = depth
        self._parent = parent
        self._target_concepts = tuple(target_concepts)
        self._target_relations = tuple(target_relations)

        if not self._target_concepts and not self._target_relations:
            raise ValueError(
                "Cada objetivo precisa de pelo menos um conceito ou uma relação."
            )

        self._children: list[Objective] = []

    @property
    def depth(self) -> int:
        return self._depth

    @property
    def parent(self) -> Objective | None:
        """None para os objetivos ligados direto à raiz."""
        return self._parent

    @property
    def target_concepts(self) -> tuple[Concept, ...]:
        return self._target_concepts

    @property
    def target_relations(self) -> tuple[Relation, ...]:
        return self._target_relations

    @property
    def targets(self) -> tuple[Concept | Relation, ...]:
        return (*self._target_concepts, *self._target_relations)

    @property
    def children(self) -> tuple[Objective, ...]:
        return tuple(self._children)

    @property
    def is_open(self) -> bool:
        return self.status == "open"

    def add_subobjective(
        self,
        description: str,
        kolb_phase: KolbPhase,
        *,
        target_concepts: Iterable[Concept],
        target_relations: Iterable[Relation],
        kind: ObjectiveKind = "normal",
        misconception: Misconception | None = None,
    ) -> Objective:
        if len(self._children) >= 4:
            raise ValueError("Um objetivo pode ter no máximo 4 filhos.")

        child = Objective(
            description,
            kolb_phase,
            depth=self.depth + 1,
            target_concepts=target_concepts,
            target_relations=target_relations,
            kind=kind,
            parent=self,
            misconception=misconception,
            id_source=self._id_source,
        )
        self._children.append(child)
        return child


class ObjectiveTree:
    def __init__(self, main_objective: str) -> None:
        self.main_objective = main_objective
        self._id_source = count(1)
        self._children: list[Objective] = []

    @property
    def children(self) -> tuple[Objective, ...]:
        return tuple(self._children)

    def add_subobjective(
        self,
        description: str,
        kolb_phase: KolbPhase,
        *,
        target_concepts: Iterable[Concept],
        target_relations: Iterable[Relation],
        kind: ObjectiveKind = "normal",
        misconception: Misconception | None = None,
    ) -> Objective:
        if len(self._children) >= 4:
            raise ValueError("A raiz pode ter no máximo 4 filhos.")

        child = Objective(
            description,
            kolb_phase,
            depth=1,
            target_concepts=target_concepts,
            target_relations=target_relations,
            kind=kind,
            misconception=misconception,
            id_source=self._id_source,
        )
        self._children.append(child)
        return child

    def get(self, objective_id: str) -> Objective:
        """O objetivo com este id, em qualquer profundidade. KeyError se não existir."""
        stack = list(self._children)
        while stack:
            objective = stack.pop()
            if objective.id == objective_id:
                return objective
            stack.extend(objective.children)
        raise KeyError(f"Objetivo não encontrado: {objective_id}.")

    def siblings(self, objective: Objective) -> tuple[Objective, ...]:
        """Os irmãos do objetivo, ele incluído, na ordem em que foram criados."""
        return objective.parent.children if objective.parent else self.children

    def next_open_sibling(self, objective: Objective) -> Objective | None:
        """O próximo irmão ainda aberto (a próxima Fase de Kolb), ou None."""
        siblings = self.siblings(objective)
        index = siblings.index(objective)
        return next((s for s in siblings[index + 1:] if s.is_open), None)

    def first_open_leaf(self, objective: Objective) -> Objective:
        """Desce pelos primeiros filhos abertos até um objetivo sem filhos abertos."""
        for child in objective.children:
            if child.is_open:
                return self.first_open_leaf(child)
        return objective

    def start(self) -> None:
        if not self._children:
            raise ValueError("A raiz precisa ter pelo menos um subobjetivo.")
