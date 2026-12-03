from dataclasses import dataclass


@dataclass(slots=True, eq=False)
class Concept:
    id: str
    label: str
    mastery: float = 0.0
    confidence: float = 0.0
    importance: float = 0.0


@dataclass(slots=True, eq=False)
class Relation:
    id: str
    type: str
    concept_a: Concept
    concept_b: Concept
    mastery: float = 0.0
    confidence: float = 0.0
    importance: float = 0.0


class KnowledgeGraph:
    def __init__(self) -> None:
        self._concepts: dict[str, Concept] = {}
        self._relations: dict[str, Relation] = {}
        self._outgoing: dict[str, list[Relation]] = {}
        self._incoming: dict[str, list[Relation]] = {}

    @property
    def concepts(self) -> tuple[Concept, ...]:
        return tuple(self._concepts.values())

    @property
    def relations(self) -> tuple[Relation, ...]:
        return tuple(self._relations.values())

    def add_concept(self, concept: Concept) -> None:
        if concept.id in self._concepts:
            raise ValueError(f"Conceito já cadastrado: {concept.id}")

        self._concepts[concept.id] = concept
        self._outgoing[concept.id] = []
        self._incoming[concept.id] = []

    def add_relation(self, relation: Relation) -> None:
        if relation.id in self._relations:
            raise ValueError(f"Relação já cadastrada: {relation.id}")

        for concept in (relation.concept_a, relation.concept_b):
            if self._concepts.get(concept.id) is not concept:
                raise ValueError(
                    f"O extremo deve ser um conceito cadastrado: {concept.id}"
                )

        self._relations[relation.id] = relation
        self._outgoing[relation.concept_a.id].append(relation)
        self._incoming[relation.concept_b.id].append(relation)

    def get_concept(self, concept_id: str) -> Concept:
        return self._concepts[concept_id]

    def get_relation(self, relation_id: str) -> Relation:
        return self._relations[relation_id]

    def outgoing(self, concept_id: str) -> tuple[Relation, ...]:
        return tuple(self._outgoing[concept_id])

    def incoming(self, concept_id: str) -> tuple[Relation, ...]:
        return tuple(self._incoming[concept_id])

    def update(
        self,
        target: Concept | Relation,
        *,
        mastery: float | None = None,
        confidence: float | None = None,
        importance: float | None = None,
    ) -> None:
        registry = self._concepts if isinstance(target, Concept) else self._relations
        if registry.get(target.id) is not target:
            raise ValueError(f"Alvo fora do grafo: {target.id}")

        if mastery is not None:
            target.mastery = mastery
        if confidence is not None:
            target.confidence = confidence
        if importance is not None:
            target.importance = importance