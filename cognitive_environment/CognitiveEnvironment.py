from threading import Lock
from collections.abc import Iterable, Mapping
from typing import Any
from maspy import Environment, Percept

from .CognitiveProfile import CognitiveProfile
from .Evidence import Evidence
from .KnowledgeGraph import Concept, KnowledgeGraph, Relation
from .Message import Message
from .MetacognitiveProfile import MetacognitiveProfile
from .Misconception import Misconception
from .ObjectiveTree import Objective, ObjectiveTree

class CognitiveEnvironment(Environment):

    def __init__(
        self,
        env_name: str,
        *,
        user_id: str,
        main_objective: str = "",
    ) -> None:
        super().__init__(env_name)
        self.user_id = user_id
        self.message_id_counter = 0
        self._lock = Lock()
        self.create(Percept("objective_tree", ObjectiveTree(main_objective)))
        self.create(Percept("knowledge_graph", KnowledgeGraph()))
        self.create(Percept("cognitive_profile", CognitiveProfile()))
        self.create(Percept("metacognitive_profile", MetacognitiveProfile()))
        self.create(Percept("messages", []))
        self.create(Percept("misconceptions", []))
        self.create(Percept("evidences", []))

    def createMessage(self, agt, text: str, role: str) -> Message:
        with self._lock:
            self.message_id_counter += 1
            message = Message(self.message_id_counter, role, text)
            percept = self.get(Percept("messages"))
            messages = list(percept.values[0])
            messages.append(message)
            self.change(percept, (messages,))
        return message

    def updateMessage(
        self,
        agt,
        message: Message,
        *,
        text: str | None = None,
        role: str | None = None,
    ) -> Message:
        percept = self.get(Percept("messages"))
        messages = list(percept.values[0])
        if message not in messages:
            raise ValueError("A mensagem não pertence a este ambiente.")

        if text is not None:
            message.content = text
        if role is not None:
            message.role = role
        self.change(percept, (messages,))
        return message

    def createMisconception(
        self,
        agt,
        misconception: Misconception | Mapping[str, Any],
    ) -> Misconception:
        misconception = self._map_misconception(misconception)
        percept = self.get(Percept("misconceptions"))
        misconceptions = list(percept.values[0])
        misconceptions.append(misconception)
        self.change(percept, (misconceptions,))
        return misconception

    def updateMisconception(
        self,
        agt,
        misconception: Misconception | Mapping[str, Any],
    ) -> Misconception:
        percept = self.get(Percept("misconceptions"))
        misconceptions = list(percept.values[0])
        mapped = self._map_misconception(misconception)
        index = self._find_misconception_index(
            misconceptions,
            misconception,
            mapped,
        )
        misconceptions[index] = mapped
        self.change(percept, (misconceptions,))
        return mapped

    def createEvidence(
        self,
        agt,
        evidence: Evidence | Mapping[str, Any],
    ) -> Evidence:
        evidence = self._map_evidence(evidence)
        percept = self.get(Percept("evidences"))
        evidences = list(percept.values[0])
        evidences.append(evidence)
        self.change(percept, (evidences,))
        return evidence

    def updateEvidence(
        self,
        agt,
        evidence: Evidence | Mapping[str, Any],
    ) -> Evidence:
        percept = self.get(Percept("evidences"))
        evidences = list(percept.values[0])
        mapped = self._map_evidence(evidence)
        index = self._find_evidence_index(evidences, evidence, mapped)
        evidences[index] = mapped
        self.change(percept, (evidences,))
        return mapped

    def createConcept(
        self,
        agt,
        concept: Concept | Mapping[str, Any],
    ) -> Concept:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        concept = self._map_concept(concept)
        graph.add_concept(concept)
        self.change(percept, (graph,))
        return concept

    def updateConcept(
        self,
        agt,
        concept: Concept | Mapping[str, Any],
    ) -> Concept:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        concept = self._map_concept(concept)
        registered = graph.get_concept(concept.id)
        graph.update(
            registered,
            mastery=concept.mastery,
            confidence=concept.confidence,
            importance=concept.importance,
        )
        registered.label = concept.label
        self.change(percept, (graph,))
        return registered

    def createRelation(
        self,
        agt,
        relation: Relation | Mapping[str, Any],
    ) -> Relation:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        relation = self._map_relation(relation, graph)
        graph.add_relation(relation)
        self.change(percept, (graph,))
        return relation

    def updateRelation(
        self,
        agt,
        relation: Relation | Mapping[str, Any],
    ) -> Relation:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        relation = self._map_relation(relation, graph)
        registered = graph.get_relation(relation.id)
        graph.update(
            registered,
            mastery=relation.mastery,
            confidence=relation.confidence,
            importance=relation.importance,
        )
        registered.type = relation.type
        registered.concept_a = relation.concept_a
        registered.concept_b = relation.concept_b
        self.change(percept, (graph,))
        return registered

    def _map_concept(self, concept: Concept | Mapping[str, Any]) -> Concept:
        if isinstance(concept, Concept):
            return concept
        if not isinstance(concept, Mapping):
            raise TypeError("Concept deve ser um Concept ou um objeto/dicionário.")

        try:
            concept_id = concept["id"]
            label = concept["label"]
        except KeyError as error:
            raise ValueError(
                f"Concept precisa dos atributos obrigatórios: {error.args[0]}."
            ) from error

        return Concept(
            str(concept_id),
            str(label),
            mastery=float(concept.get("mastery", 0.0)),
            confidence=float(concept.get("confidence", 0.0)),
            importance=float(concept.get("importance", 0.0)),
        )

    def _map_relation(
        self,
        relation: Relation | Mapping[str, Any],
        graph: KnowledgeGraph,
    ) -> Relation:
        if isinstance(relation, Relation):
            return relation
        if not isinstance(relation, Mapping):
            raise TypeError("Relation deve ser uma Relation ou um objeto/dicionário.")

        required = ("id", "type")
        missing = [field for field in required if field not in relation]
        if missing:
            raise ValueError(
                f"Relation precisa dos atributos obrigatórios: {', '.join(missing)}."
            )

        concept_a = self._resolve_relation_concept(relation, "concept_a", "concept_a_id", graph)
        concept_b = self._resolve_relation_concept(relation, "concept_b", "concept_b_id", graph)
        return Relation(
            str(relation["id"]),
            str(relation["type"]),
            concept_a,
            concept_b,
            mastery=float(relation.get("mastery", 0.0)),
            confidence=float(relation.get("confidence", 0.0)),
            importance=float(relation.get("importance", 0.0)),
        )

    def _resolve_relation_concept(
        self,
        relation: Mapping[str, Any],
        object_key: str,
        id_key: str,
        graph: KnowledgeGraph,
    ) -> Concept:
        value = relation.get(object_key)
        if value is None:
            value = relation.get(id_key)
        if isinstance(value, Concept):
            return value
        if isinstance(value, Mapping):
            return graph.get_concept(str(value["id"]))
        if value is None:
            raise ValueError(f"Relation precisa de {object_key} ou {id_key}.")
        return graph.get_concept(str(value))

    def _map_evidence(
        self,
        evidence: Evidence | Mapping[str, Any],
    ) -> Evidence:
        if isinstance(evidence, Evidence):
            return evidence
        if not isinstance(evidence, Mapping):
            raise TypeError("Evidence deve ser uma Evidence ou um objeto/dicionário.")

        required = ("description", "result", "type", "message", "confidence")
        missing = [field for field in required if field not in evidence]
        if missing:
            raise ValueError(
                f"Evidence precisa dos atributos obrigatórios: {', '.join(missing)}."
            )

        return Evidence(
            str(evidence["description"]),
            str(evidence["result"]),
            evidence["type"],
            self._resolve_message(evidence["message"]),
            int(evidence["confidence"]),
            target_concepts=self._resolve_concepts(evidence.get("target_concepts", [])),
            target_relations=self._resolve_relations(evidence.get("target_relations", [])),
        )

    def _map_misconception(
        self,
        misconception: Misconception | Mapping[str, Any],
    ) -> Misconception:
        if isinstance(misconception, Misconception):
            return misconception
        if not isinstance(misconception, Mapping):
            raise TypeError(
                "Misconception deve ser uma Misconception ou um objeto/dicionário."
            )

        required = ("description", "importance", "messages", "confidence")
        missing = [field for field in required if field not in misconception]
        if missing:
            raise ValueError(
                "Misconception precisa dos atributos obrigatórios: "
                f"{', '.join(missing)}."
            )

        messages = [
            self._resolve_message(message)
            for message in misconception["messages"]
        ]
        return Misconception(
            str(misconception["description"]),
            float(misconception["importance"]),
            messages,
            int(misconception["confidence"]),
            active=bool(misconception.get("active", True)),
            age=int(misconception.get("age", 0)),
            target_concepts=self._resolve_concepts(
                misconception.get("target_concepts", [])
            ),
            target_relations=self._resolve_relations(
                misconception.get("target_relations", [])
            ),
        )

    def _resolve_message(self, message: Message | Mapping[str, Any] | int | str) -> Message:
        if isinstance(message, Message):
            return message
        percept = self.get(Percept("messages"))
        messages = list(percept.values[0])
        if isinstance(message, Mapping):
            message = message.get("id")
        for candidate in messages:
            if candidate.id == message or str(candidate.id) == str(message):
                return candidate
        raise ValueError(f"Message não encontrada no ambiente: {message}.")

    def _resolve_concepts(
        self,
        values: Iterable[Concept | Mapping[str, Any] | str],
    ) -> tuple[Concept, ...]:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        concepts = []
        for value in values:
            if isinstance(value, Concept):
                concepts.append(value)
            elif isinstance(value, Mapping):
                concepts.append(graph.get_concept(str(value["id"])))
            else:
                concepts.append(graph.get_concept(str(value)))
        return tuple(concepts)

    def _resolve_relations(
        self,
        values: Iterable[Relation | Mapping[str, Any] | str],
    ) -> tuple[Relation, ...]:
        percept = self.get(Percept("knowledge_graph"))
        graph = percept.values[0]
        relations = []
        for value in values:
            if isinstance(value, Relation):
                relations.append(value)
            elif isinstance(value, Mapping):
                relations.append(graph.get_relation(str(value["id"])))
            else:
                relations.append(graph.get_relation(str(value)))
        return tuple(relations)

    def _find_misconception_index(
        self,
        misconceptions: list[Misconception],
        source: Misconception | Mapping[str, Any],
        mapped: Misconception,
    ) -> int:
        if isinstance(source, Misconception) and source in misconceptions:
            return misconceptions.index(source)
        for index, current in enumerate(misconceptions):
            if current.description == mapped.description:
                return index
        raise ValueError("A misconception não pertence a este ambiente.")

    def _find_evidence_index(
        self,
        evidences: list[Evidence],
        source: Evidence | Mapping[str, Any],
        mapped: Evidence,
    ) -> int:
        if isinstance(source, Evidence) and source in evidences:
            return evidences.index(source)
        for index, current in enumerate(evidences):
            if (
                current.description == mapped.description
                and current.message is mapped.message
            ):
                return index
        raise ValueError("A evidência não pertence a este ambiente.")

    def updateCognitiveProfile(
        self,
        agt,
        *,
        cognitive_load: float | None = None,
        engagement: float | None = None,
        curiosity_triggered: bool | None = None,
    ) -> CognitiveProfile:
        percept = self.get(Percept("cognitive_profile"))
        profile = percept.values[0]
        if cognitive_load is not None:
            profile.cognitive_load = cognitive_load
        if engagement is not None:
            profile.engagement = engagement
        if curiosity_triggered is not None:
            profile.curiosity_triggered = curiosity_triggered
        self.change(percept, (profile,))
        return profile

    def updateMetacognitiveProfile(
        self,
        agt,
        *,
        reflection_depth_avg: float | None = None,
        strategy_awareness: float | None = None,
    ) -> MetacognitiveProfile:
        percept = self.get(Percept("metacognitive_profile"))
        profile = percept.values[0]
        if reflection_depth_avg is not None:
            profile.reflection_depth_avg = reflection_depth_avg
        if strategy_awareness is not None:
            profile.strategy_awareness = strategy_awareness
        self.change(percept, (profile,))
        return profile

    def createObjective(
        self,
        agt,
        description: str,
        kolb_phase,
        *,
        parent: Objective | None = None,
        target_concepts: Iterable[Concept],
        target_relations: Iterable[Relation],
    ) -> Objective:
        percept = self.get(Percept("objective_tree"))
        tree = percept.values[0]
        if parent is None:
            objective = tree.add_subobjective(
                description,
                kolb_phase,
                target_concepts=target_concepts,
                target_relations=target_relations,
            )
        else:
            objective = parent.add_subobjective(
                description,
                kolb_phase,
                target_concepts=target_concepts,
                target_relations=target_relations,
            )
        self.change(percept, (tree,))
        return objective

    def updateObjective(
        self,
        agt,
        objective: Objective,
        *,
        description: str | None = None,
        kolb_phase=None,
    ) -> Objective:
        if kolb_phase is not None and kolb_phase not in ("EC", "OR", "CA", "EA"):
            raise ValueError(f"Fase de Kolb inválida: {kolb_phase}")
        if description is not None:
            objective.description = description
        if kolb_phase is not None:
            objective.kolb_phase = kolb_phase

        percept = self.get(Percept("objective_tree"))
        tree = percept.values[0]
        self.change(percept, (tree,))
        return objective

    def updateObjectiveTree(self, agt, main_objective: str) -> ObjectiveTree:
        percept = self.get(Percept("objective_tree"))
        tree = percept.values[0]
        tree.main_objective = main_objective
        self.change(percept, (tree,))
        return tree