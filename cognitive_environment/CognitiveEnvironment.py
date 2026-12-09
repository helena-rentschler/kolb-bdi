from threading import Lock
from collections.abc import Iterable, Mapping
from typing import Any
from maspy import ActionFailed, Environment, Percept

from .CognitiveProfile import CognitiveProfile
from .Evidence import Evidence
from .KnowledgeGraph import Concept, KnowledgeGraph, Relation
from .Message import Message, MessageType
from .MetacognitiveProfile import MetacognitiveProfile
from .Misconception import Misconception
from .ObjectiveTree import Objective, ObjectiveKind, ObjectiveTree
from .constants import COGNITIVE_LOAD_LIMIAR

ENV_NAME = "Cognitive"
"""Nome do ambiente. Crenças vindas de percepção têm este nome como fonte."""


class CognitiveEnvironment(Environment):

    def __init__(
        self,
        env_name: str = ENV_NAME,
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
        self.create(Percept("cognitive_overload", False))
        self.create(Percept("metacognitive_profile", MetacognitiveProfile()))
        self.create(Percept("messages", []))
        self.create(Percept("misconceptions", []))
        self.create(Percept("evidences", []))
        self.create(Percept("insistance_counter", 0))
        self.create(Percept("offtopic_counter", 0))

    def _percept(self, name: str) -> Percept:
        percept = self.get(Percept(name), ck_values=False)
        if percept is None:
            raise KeyError(f"Percepção não encontrada no ambiente: {name}.")
        return percept

    def createMessage(self, agt, text: str, role: str) -> Message:
        with self._lock:
            self.message_id_counter += 1
            message = Message(self.message_id_counter, role, text)
            percept = self._percept("messages")
            messages = list(percept.values)
            messages.append(message)
            self.change(percept, values=(messages,))
        return message

    def updateMessage(
        self,
        agt,
        message: Message,
        *,
        text: str | None = None,
        role: str | None = None,
    ) -> Message:
        percept = self._percept("messages")
        messages = list(percept.values)
        if message not in messages:
            raise ValueError("A mensagem não pertence a este ambiente.")

        if text is not None:
            message.content = text
        if role is not None:
            message.role = role
        self.change(percept, values=(messages,))
        return message

    def createMisconception(
        self,
        agt,
        misconception: Misconception | Mapping[str, Any],
    ) -> Misconception:
        misconception = self._map_misconception(misconception)
        percept = self._percept("misconceptions")
        misconceptions = list(percept.values)
        misconceptions.append(misconception)
        self.change(percept, values=(misconceptions,))
        self._register_misconception_in_graph(misconception)
        self._create_or_change("misconception_to_review", misconception.messages[-1].id)
        return misconception

    def reinforceMisconception(
        self,
        agt,
        misconception: Misconception,
        message: Message | int,
    ) -> Misconception:
        """Um equívoco ativo do aluno reapareceu numa nova mensagem."""
        percept = self._percept("misconceptions")
        misconceptions = list(percept.values)
        if misconception not in misconceptions:
            raise ValueError("A misconception não pertence a este ambiente.")
        misconception.add_message(self._resolve_message(message))
        misconception.active = True
        self.change(percept, values=(misconceptions,))
        self._register_misconception_in_graph(misconception)
        self._create_or_change("misconception_to_review", misconception.messages[-1].id)
        return misconception

    def clearMisconceptionToReview(self, agt) -> None:
        """O Orchestrator já olhou os equívocos da mensagem."""
        percept = self.get(Percept("misconception_to_review"), ck_values=False)
        if percept is not None:
            self.delete(percept)

    def _register_misconception_in_graph(self, misconception: Misconception) -> None:
        """Equívoco detectado: o domínio dos alvos desce (β) e a confiança sobe (γ)."""
        percept = self._percept("knowledge_graph")
        graph = percept.values
        for target in (*misconception.target_concepts, *misconception.target_relations):
            graph.lower_mastery(target)
            graph.add_evidence(target)
        self.change(percept, values=(graph,))

    def updateMisconception(
        self,
        agt,
        misconception: Misconception | Mapping[str, Any],
    ) -> Misconception:
        percept = self._percept("misconceptions")
        misconceptions = list(percept.values)
        mapped = self._map_misconception(misconception)
        index = self._find_misconception_index(
            misconceptions,
            misconception,
            mapped,
        )
        misconceptions[index] = mapped
        self.change(percept, values=(misconceptions,))
        return mapped

    def createEvidence(
        self,
        agt,
        evidence: Evidence | Mapping[str, Any],
    ) -> Evidence:
        evidence = self._map_evidence(evidence)
        percept = self._percept("evidences")
        evidences = list(percept.values)
        evidences.append(evidence)
        self.change(percept, values=(evidences,))

        graph_percept = self._percept("knowledge_graph")
        graph = graph_percept.values
        for target in (*evidence.target_concepts, *evidence.target_relations):
            graph.add_evidence(target)
        self.change(graph_percept, values=(graph,))
        if evidence.type is MessageType.ANSWER:
            self._create_or_change("evidence_to_judge", evidence.message.id)
        else:
            self._create_or_change("message_to_route", evidence.message.id)
        return evidence

    def clearMessageToRoute(self, agt) -> None:
        """O Orchestrator já encaminhou a mensagem que não é resposta."""
        pending = self.get(Percept("message_to_route"), ck_values=False)
        if pending is not None:
            self.delete(pending)

    def clearEvidenceToJudge(self, agt) -> None:
        """A resposta não será julgada: o turno foi para um Subobjetivo."""
        pending = self.get(Percept("evidence_to_judge"), ck_values=False)
        if pending is not None:
            self.delete(pending)

    def recordFulfilment(self, agt, message_id: int, fulfilled: bool) -> Evidence:
        """O julgamento (L4) da Evidência de uma resposta: cumpre ou não o Objetivo atual."""
        percept = self._percept("evidences")
        evidences = list(percept.values)
        evidence = next((e for e in evidences if e.message.id == message_id), None)
        if evidence is None:
            raise ActionFailed(f"no_evidence_for_message_{message_id}")
        evidence.fulfills_objective = fulfilled
        self.change(percept, values=(evidences,))
        pending = self.get(Percept("evidence_to_judge"), ck_values=False)
        if pending is not None and pending.values == message_id:
            self.delete(pending)
        return evidence

    def updateEvidence(
        self,
        agt,
        evidence: Evidence | Mapping[str, Any],
    ) -> Evidence:
        percept = self._percept("evidences")
        evidences = list(percept.values)
        mapped = self._map_evidence(evidence)
        index = self._find_evidence_index(evidences, evidence, mapped)
        evidences[index] = mapped
        self.change(percept, values=(evidences,))
        return mapped

    def createConcept(
        self,
        agt,
        concept: Concept | Mapping[str, Any],
    ) -> Concept:
        percept = self._percept("knowledge_graph")
        graph = percept.values
        concept = self._map_concept(concept)
        graph.add_concept(concept)
        self.change(percept, values=(graph,))
        return concept

    def updateConcept(
        self,
        agt,
        concept: Concept | Mapping[str, Any],
    ) -> Concept:
        percept = self._percept("knowledge_graph")
        graph = percept.values
        concept = self._map_concept(concept)
        registered = graph.get_concept(concept.id)
        graph.update(
            registered,
            mastery=concept.mastery,
            confidence=concept.confidence,
            importance=concept.importance,
        )
        registered.label = concept.label
        self.change(percept, values=(graph,))
        return registered

    def createRelation(
        self,
        agt,
        relation: Relation | Mapping[str, Any],
    ) -> Relation:
        percept = self._percept("knowledge_graph")
        graph = percept.values
        relation = self._map_relation(relation, graph)
        graph.add_relation(relation)
        self.change(percept, values=(graph,))
        return relation

    def updateRelation(
        self,
        agt,
        relation: Relation | Mapping[str, Any],
    ) -> Relation:
        percept = self._percept("knowledge_graph")
        graph = percept.values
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
        self.change(percept, values=(graph,))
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

        required = ("description", "type", "message")
        missing = [field for field in required if field not in evidence]
        if missing:
            raise ValueError(
                f"Evidence precisa dos atributos obrigatórios: {', '.join(missing)}."
            )

        return Evidence(
            str(evidence["description"]),
            evidence["type"],
            self._resolve_message(evidence["message"]),
            fulfills_objective=evidence.get("fulfills_objective"),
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

        required = ("description", "importance", "messages")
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
        percept = self._percept("messages")
        messages = list(percept.values)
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
        percept = self._percept("knowledge_graph")
        graph = percept.values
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
        percept = self._percept("knowledge_graph")
        graph = percept.values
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
        percept = self._percept("cognitive_profile")
        profile = percept.values
        if cognitive_load is not None:
            profile.cognitive_load = cognitive_load
            self._create_or_change("cognitive_overload", cognitive_load > COGNITIVE_LOAD_LIMIAR)
        if engagement is not None:
            profile.engagement = engagement
        if curiosity_triggered is not None:
            profile.curiosity_triggered = curiosity_triggered
        self.change(percept, values=(profile,))
        return profile

    def updateMetacognitiveProfile(
        self,
        agt,
        *,
        reflection_depth_avg: float | None = None,
        strategy_awareness: float | None = None,
    ) -> MetacognitiveProfile:
        percept = self._percept("metacognitive_profile")
        profile = percept.values
        if reflection_depth_avg is not None:
            profile.reflection_depth_avg = reflection_depth_avg
        if strategy_awareness is not None:
            profile.strategy_awareness = strategy_awareness
        self.change(percept, values=(profile,))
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
        kind: ObjectiveKind = "normal",
        misconception: Misconception | None = None,
    ) -> Objective:
        percept = self._percept("objective_tree")
        tree = percept.values
        owner = tree if parent is None else parent
        objective = owner.add_subobjective(
            description,
            kolb_phase,
            target_concepts=target_concepts,
            target_relations=target_relations,
            kind=kind,
            misconception=misconception,
        )
        self.change(percept, values=(tree,))
        return objective

    def _objective(self, objective: Objective | str) -> Objective:
        """Aceita o objetivo ou o seu id."""
        if isinstance(objective, str):
            return self._percept("objective_tree").values.get(objective)
        return objective

    def setCurrentObjective(self, agt, objective: Objective | str) -> Objective:
        """Muda o Objetivo atual. As percepções current_goal e current_goal_id só existem depois do primeiro."""
        objective = self._objective(objective)
        if not objective.is_open:
            raise ValueError("O objetivo atual precisa estar aberto.")
        self._create_or_change("current_goal", objective)
        self._create_or_change("current_goal_id", objective.id)
        self._create_or_change("current_goal_kind", objective.kind)
        self._set_counter("insistance_counter", 0)
        self._set_counter("offtopic_counter", 0)
        return objective

    # Sessão

    def setLearningIntent(self, agt, text: str) -> str:
        """A primeira mensagem do aluno: o que ele quer aprender. O Tracker percebe e cria o grafo."""
        self._create_or_change("learning_intent", text)
        return text

    def setFinishRequest(self, agt) -> None:
        """O aluno pediu para encerrar o Objetivo atual. O Orchestrator percebe e o marca como pulado."""
        self._create_or_change("finish_request", True)

    def restartSubject(self, agt) -> None:
        """Volta ao começo da sessão: sem grafo, sem árvore e sem intenção de aprendizagem.

        A próxima mensagem do aluno vira a nova intenção e o grafo é montado de novo.
        """
        self.change(self._percept("knowledge_graph"), values=(KnowledgeGraph(),))
        self.change(self._percept("objective_tree"), values=(ObjectiveTree(""),))
        for name in ("learning_intent", "knowledge_graph_ready", "knowledge_graph_source"):
            percept = self.get(Percept(name), ck_values=False)
            if percept is not None:
                self.delete(percept)

    def clearFinishRequest(self, agt) -> None:
        percept = self.get(Percept("finish_request"), ck_values=False)
        if percept is not None:
            self.delete(percept)

    def _create_or_change(self, name: str, value: Any) -> None:
        percept = self.get(Percept(name), ck_values=False)
        if percept is None:
            self.create(Percept(name, value))
        else:
            self.change(percept, values=(value,))

    # Contadores (zeram quando o Objetivo atual muda)

    def incrementInsistance(self, agt) -> int:
        """Mensagem no assunto que não cumpre o Objetivo atual."""
        return self._set_counter("insistance_counter", self._percept("insistance_counter").values + 1)

    def incrementOfftopic(self, agt) -> int:
        """Mensagem Fora do assunto."""
        return self._set_counter("offtopic_counter", self._percept("offtopic_counter").values + 1)

    def resetOfftopic(self, agt) -> int:
        """Uma resposta no assunto zera o contador de fora do assunto."""
        return self._set_counter("offtopic_counter", 0)

    def _set_counter(self, name: str, value: int) -> int:
        self.change(self._percept(name), values=(value,))
        return value

    def returnToParentObjective(self, agt) -> Objective:
        """Encerrado um Subobjetivo criado na sessão, a sessão volta ao objetivo pai."""
        current = self._percept("current_goal").values
        if current.parent is None or not current.parent.is_open:
            raise ActionFailed("no_open_parent_objective")
        return self.setCurrentObjective(agt, current.parent)

    def selectFirstObjective(self, agt) -> Objective:
        """O primeiro objetivo da sessão: o primeiro objetivo aberto do ramo EC."""
        tree = self._percept("objective_tree").values
        ec = next((o for o in tree.children if o.kolb_phase == "EC" and o.is_open), None)
        if ec is None:
            raise ActionFailed("no_open_ec_objective")
        return self.setCurrentObjective(agt, tree.first_open_leaf(ec))

    def selectNextKolbPhase(self, agt) -> Objective:
        """Passa para o próximo irmão aberto do Objetivo atual (a próxima Fase de Kolb).

        Sem irmão aberto, o ramo acabou: ele é encerrado (se todos os filhos já estão) e a
        busca sobe para o próximo ramo aberto. Falha (ActionFailed) quando a trilha acabou.
        """
        tree = self._percept("objective_tree").values
        objective = self._percept("current_goal").values
        while objective is not None:
            following = tree.next_open_sibling(objective)
            if following is not None:
                return self.setCurrentObjective(agt, tree.first_open_leaf(following))
            parent = objective.parent
            if objective.kind != "normal" and parent is not None and parent.is_open:
                # Acabaram os subobjetivos da sessão (reforço): o aluno volta ao objetivo de origem.
                return self.setCurrentObjective(agt, parent)
            if parent is not None and parent.is_open and not any(c.is_open for c in parent.children):
                self._close_objective(parent, "fulfilled")
            objective = parent
        raise ActionFailed("no_next_kolb_phase")

    def markObjectiveFulfilled(self, agt, objective: Objective | str) -> Objective:
        """Objetivo cumprido (julgado pelo LLM, L4/L5).

        O domínio dos alvos sobe (α) e a confiança sobe (γ). Se for um
        Subobjetivo de esclarecimento, o equívoco dele fica resolvido.
        """
        objective = self._close_objective(objective, "fulfilled")
        graph_percept = self._percept("knowledge_graph")
        graph = graph_percept.values
        for target in objective.targets:
            graph.raise_mastery(target)
            graph.add_evidence(target)
        self.change(graph_percept, values=(graph,))

        if objective.kind == "clarification" and objective.misconception is not None:
            objective.misconception.active = False
            misconceptions = self._percept("misconceptions")
            self.change(misconceptions, values=(list(misconceptions.values),))
        return objective

    def markObjectiveSkipped(self, agt, objective: Objective | str) -> Objective:
        """Objetivo pulado: o aluno pediu para encerrar sem cumprir. Não mexe no grafo."""
        return self._close_objective(objective, "skipped")

    def _close_objective(self, objective: Objective | str, status: str) -> Objective:
        objective = self._objective(objective)
        if not objective.is_open:
            raise ValueError(f"O objetivo já está encerrado ({objective.status}).")
        objective.status = status
        tree = self._percept("objective_tree")
        self.change(tree, values=(tree.values,))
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

        percept = self._percept("objective_tree")
        tree = percept.values
        self.change(percept, values=(tree,))
        return objective

    # Carga do grafo e da árvore (por enquanto, de arquivos mockados em data/)

    def loadKnowledgeGraph(
        self, agt, data: Mapping[str, Any], source: str = "subject"
    ) -> KnowledgeGraph:
        """Cria os conceitos e relações e sinaliza knowledge_graph_ready.

        Domínio e confiança sempre começam em 0, mesmo que o arquivo traga outros valores.
        source: "subject" para o grafo escrito à mão do assunto, "llm" para o gerado (L1).
        """
        self._create_or_change("knowledge_graph_source", source)
        for concept in data.get("concepts", []):
            self.createConcept(agt, {**concept, "mastery": 0.0, "confidence": 0.0})
        for relation in data.get("relations", []):
            self.createRelation(agt, {**relation, "mastery": 0.0, "confidence": 0.0})
        self._create_or_change("knowledge_graph_ready", True)
        return self._percept("knowledge_graph").values

    def loadObjectiveTree(self, agt, data: Mapping[str, Any]) -> ObjectiveTree:
        """Monta a árvore de objetivos a partir do grafo já carregado."""
        percept = self._percept("objective_tree")
        tree = percept.values
        tree.main_objective = str(data.get("main_objective", tree.main_objective))

        def add(owner, spec: Mapping[str, Any]) -> None:
            objective = owner.add_subobjective(
                str(spec["description"]),
                spec["kolb_phase"],
                target_concepts=self._resolve_concepts(spec.get("target_concepts", [])),
                target_relations=self._resolve_relations(spec.get("target_relations", [])),
            )
            for child in spec.get("children", []):
                add(objective, child)

        for spec in data.get("objectives", []):
            add(tree, spec)
        self.change(percept, values=(tree,))
        return tree

    def updateObjectiveTree(self, agt, main_objective: str) -> ObjectiveTree:
        percept = self._percept("objective_tree")
        tree = percept.values
        tree.main_objective = main_objective
        self.change(percept, values=(tree,))
        return tree