from __future__ import annotations
from .KnowledgeGraph import Concept, Relation
from collections.abc import Iterable
from typing import Literal

KolbPhase = Literal["EC", "OR", "CA", "EA"]


class Objective:
    def __init__(
        self,
        description: str,
        kolb_phase: KolbPhase,
        depth: int,
        *,
        target_concepts: Iterable[Concept],
        target_relations: Iterable[Relation],
    ) -> None:
        if kolb_phase not in ("EC", "OR", "CA", "EA"):
            raise ValueError(f"Fase de Kolb inválida: {kolb_phase}")

        self.description = description
        self.kolb_phase = kolb_phase
        self._depth = depth
        self._target_concepts = tuple(target_concepts)
        self._target_relations = tuple(target_relations)

        if not self._target_concepts or not self._target_relations:
            raise ValueError(
                "Cada objetivo precisa de pelo menos um conceito e uma relação."
            )

        self._children: list[Objective] = []

    @property
    def depth(self) -> int:
        return self._depth

    @property
    def target_concepts(self) -> tuple[Concept, ...]:
        return self._target_concepts

    @property
    def target_relations(self) -> tuple[Relation, ...]:
        return self._target_relations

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
    ) -> Objective:
        if len(self._children) >= 4:
            raise ValueError("Um objetivo pode ter no máximo 4 filhos.")

        child = Objective(
            description,
            kolb_phase,
            depth=self.depth + 1,
            target_concepts=target_concepts,
            target_relations=target_relations,
        )
        self._children.append(child)
        return child


class ObjectiveTree:
    def __init__(self, main_objective: str) -> None:
        self.main_objective = main_objective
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
    ) -> Objective:
        if len(self._children) >= 4:
            raise ValueError("A raiz pode ter no máximo 4 filhos.")

        child = Objective(
            description,
            kolb_phase,
            depth=1,
            target_concepts=target_concepts,
            target_relations=target_relations,
        )
        self._children.append(child)
        return child

    def start(self) -> None:
        if not self._children:
            raise ValueError("A raiz precisa ter pelo menos um subobjetivo.")