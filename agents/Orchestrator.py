from threading import Lock

from maspy import *

from cognitive_environment.assessment import (
    is_off_topic,
    lacuna,
    most_relevant_misconception,
    relevance_to_objective,
)
from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.constants import INSISTANCE_THRESHOLD, MAX_DEPTH, OFFTOPIC_N
from cognitive_environment.KnowledgeGraph import Relation
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.compose import build_compose_request
from llm.forms import (
    FacilitatorChoiceOutput,
    LacunaPhasesOutput,
    fulfilment_form,
    reinforcement_fulfilment_form,
)

FULFILMENT_PROMPT = "fulfilment"
FULFILMENT_PROMPT_VERSION = 1
LACUNA_PROMPT = "lacuna_phases"
LACUNA_PROMPT_VERSION = 1
REINFORCEMENT_PROMPT = "reinforcement_fulfilment"
REINFORCEMENT_PROMPT_VERSION = 1
FREE_FACILITATOR_PROMPT = "free_facilitator"
FREE_FACILITATOR_PROMPT_VERSION = 1


class Orchestrator(Agent):
    """Gerencia a árvore de objetivos e decide a próxima intervenção."""

    def __init__(
        self,
        agent_name: str = "Orchestrator",
        subject: str = "fracoes",
        *,
        llm: LLMClient,
    ) -> None:
        super().__init__(agent_name)
        self.llm = llm
        self._clarification_lock = Lock()
        self.add(Belief("subject", subject, adds_event=False))

    # Início da sessão

    @pl(gain, Belief("knowledge_graph_ready", Any, ENV_NAME), Belief("subject", Any))
    def build_objective_tree(self, src, ready, subject) -> None:
        # Por enquanto a árvore vem mockada em data/. Depois: L2, gerada pelo LLM.
        self.loadObjectiveTree(load_mock(subject, "objective_tree"))
        self.add(Goal("select_first_objective"))

    @pl(gain, Goal("select_first_objective"))
    def select_first_objective(self, src) -> None:
        # O primeiro objetivo é sempre o da fase EC.
        self.selectFirstObjective()
        self.add(Goal("request_speech", "new_objective"), instant=False)

    # Pedido de encerrar o Objetivo atual (Objetivo pulado)

    @pl(gain, Belief("finish_request", Any, ENV_NAME), Belief("current_goal_id", Any, ENV_NAME))
    def skip_current_objective(self, src, requested, current) -> None:
        self.markObjectiveSkipped(current)
        self.clearFinishRequest()
        self.add(Goal("select_next_kolb_phase", "skipped"))

    @pl(gain, Belief("finish_request", Any, ENV_NAME), ~Belief("current_goal_id", Any, ENV_NAME))
    def ignore_finish_request(self, src, requested) -> None:
        # Ainda não há Objetivo atual para pular.
        self.clearFinishRequest()

    # Carga cognitiva acima do limiar: o primeiro ramo, antes de equívoco e de cumprimento

    @staticmethod
    def can_relieve(objective) -> bool:
        return (
            objective.depth < MAX_DEPTH
            and len(objective.children) < 4
            and all(child.kind != "load_relief" for child in objective.children)
        )

    def relief_takes_turn(self, objective) -> bool:
        """Alívio de carga vem antes do esclarecimento: o aluno sobrecarregado não recebe os dois."""
        return (
            self.get(Belief("cognitive_overload", True, ENV_NAME), ck_src=False) is not None
            and objective.kind != "load_relief"
            and self.can_relieve(objective)
        )

    # A ordem importa: o MASPY executa o primeiro plano aplicável, e este vem antes de answer_to_judge
    # (e relieve_overload_on_message, antes de message_to_route).
    @pl(
        gain,
        Belief("evidence_to_judge", Any, ENV_NAME),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("cognitive_overload", True, ENV_NAME),
            ~Belief("current_goal_kind", "load_relief", ENV_NAME),
        ],
    )
    def relieve_overload(self, src, message_id, objective) -> None:
        self.add(Goal("relieve_load", (message_id, "Answer")))

    @pl(
        gain,
        Belief("message_to_route", Any, ENV_NAME),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("cognitive_overload", True, ENV_NAME),
            ~Belief("current_goal_kind", "load_relief", ENV_NAME),
        ],
    )
    def relieve_overload_on_message(self, src, message_id, objective) -> None:
        self.add(Goal("relieve_load", (message_id, "free")))

    @pl(gain, Goal("relieve_load", (Any, Any)), Belief("current_goal", Any, ENV_NAME))
    def relieve_load(self, src, turn, objective) -> None:
        if not self.can_relieve(objective):
            raise ActionFailed("no_room_for_load_relief")
        try:
            relief = self.createObjective(
                f"Simplificar e organizar: {objective.description}",
                "CA",
                parent=objective,
                target_concepts=objective.target_concepts,
                target_relations=objective.target_relations,
                kind="load_relief",
            )
        except ValueError as error:
            raise ActionFailed(str(error)) from error
        self.clearEvidenceToJudge()
        self.clearMessageToRoute()
        self.setCurrentObjective(relief)
        self.add(Goal("request_speech", "relieve_load"), instant=False)

    # Sem espaço para o alívio, o turno segue o fluxo da sua mensagem.

    @pl(failure, Goal("relieve_load", (Any, "Answer")))
    def answer_without_relief(self, src, turn) -> None:
        self.add(Goal("judge_answer", turn[0]))

    @pl(failure, Goal("relieve_load", (Any, "free")))
    def message_without_relief(self, src, turn) -> None:
        self.add(Goal("route_message", turn[0]))

    # Equívoco relevante para o Objetivo atual: o Orchestrator olha primeiro para o aluno

    def clarifiable_misconception(self, message_id, objective, misconceptions):
        if objective.depth >= MAX_DEPTH or len(objective.children) >= 4:
            return None
        candidates = [
            m
            for m in misconceptions
            if m.active
            and m.messages[-1].id == message_id
            and not self.is_being_clarified(m, objective)
        ]
        return most_relevant_misconception(candidates, objective.targets)

    def turn_goes_to_clarification(self, message_id, objective, misconceptions) -> bool:
        """O turno com equívoco relevante vira esclarecimento e não é julgado."""
        if self.get(Belief("clarified_turn", message_id), ck_src=False) is not None:
            return True
        return self.clarifiable_misconception(message_id, objective, misconceptions) is not None

    @staticmethod
    def is_being_clarified(misconception, objective) -> bool:
        return objective.misconception is misconception or any(
            child.is_open and child.misconception is misconception for child in objective.children
        )

    @pl(
        gain,
        Belief("misconception_to_review", Any, ENV_NAME),
        [Belief("current_goal", Any, ENV_NAME), Belief("misconceptions", Any, ENV_NAME)],
    )
    def review_misconception(self, src, message_id, objective, misconceptions) -> None:
        self.clearMisconceptionToReview()
        if self.relief_takes_turn(objective):
            return
        misconception = self.clarifiable_misconception(message_id, objective, misconceptions)
        if misconception is not None:
            self.add(Goal("clarify_misconception", misconception))

    @pl(
        gain,
        Belief("misconception_to_review", Any, ENV_NAME),
        ~Belief("current_goal", Any, ENV_NAME),
    )
    def ignore_misconception_without_objective(self, src, message_id) -> None:
        self.clearMisconceptionToReview()

    @pl(gain, Goal("clarify_misconception", Any), Belief("current_goal", Any, ENV_NAME))
    def clarify_misconception(self, src, misconception, objective) -> None:
        with self._clarification_lock:
            if self.is_being_clarified(misconception, objective):
                return
            self.add(Belief("clarified_turn", misconception.messages[-1].id, adds_event=False))
            self.clearEvidenceToJudge()
            try:
                clarification = self.createObjective(
                    f"Esclarecer: {misconception.description}",
                    objective.kolb_phase,
                    parent=objective,
                    target_concepts=misconception.target_concepts,
                    target_relations=misconception.target_relations,
                    kind="clarification",
                    misconception=misconception,
                )
            except ValueError as error:
                raise ActionFailed(str(error)) from error
            self.setCurrentObjective(clarification)
        self.add(Goal("request_clarification"), instant=False)

    @pl(failure, Goal("clarify_misconception", Any))
    def clarification_not_created(self, src, misconception) -> None:
        self.print(f"Subobjetivo de esclarecimento não criado: {misconception.description}.")

    @pl(
        gain,
        Goal("request_clarification"),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_clarification(self, src, current, messages) -> None:
        request = build_compose_request(
            "clarify", current, messages, focus=current.misconception.description
        )
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    # Resposta do aluno: a Evidência criada pelo Tracker é julgada contra o Objetivo atual (L4)

    # A ordem importa: relieve_overload vem antes e, sem espaço para o alívio, devolve o turno a judge_answer.
    @pl(gain, Belief("evidence_to_judge", Any, ENV_NAME), Belief("current_goal", Any, ENV_NAME))
    def answer_to_judge(self, src, message_id, objective) -> None:
        self.add(Goal("judge_answer", message_id))

    @pl(
        gain,
        Goal("judge_answer", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
            ~Belief("current_goal_kind", "reinforcement", ENV_NAME),
        ],
    )
    def judge_answer(self, src, message_id, objective, misconceptions) -> None:
        if self.turn_goes_to_clarification(message_id, objective, misconceptions):
            return
        self.add(Goal("judge_fulfilment", message_id))

    # Com Subobjetivos de reforço abertos, a resposta vai para L5 em vez de L4

    @pl(
        gain,
        Goal("judge_answer", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
            Belief("current_goal_kind", "reinforcement", ENV_NAME),
        ],
    )
    def judge_reinforced_answer(self, src, message_id, objective, misconceptions) -> None:
        if self.turn_goes_to_clarification(message_id, objective, misconceptions):
            return
        self.add(Goal("judge_reinforcements", message_id))

    @pl(
        gain,
        Goal("judge_fulfilment", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
            Belief("evidences", Any, ENV_NAME),
        ],
    )
    def judge_fulfilment(self, src, message_id, objective, messages, evidences) -> None:
        message = next(m for m in messages if m.id == message_id)
        try:
            judgement = self.llm.ask(
                CallPoint.L4,
                fulfilment_form(message.content),
                message_id=message_id,
                prompt_name=FULFILMENT_PROMPT,
                version=FULFILMENT_PROMPT_VERSION,
                variables={
                    "objetivo": objective.description,
                    "fase": objective.kolb_phase,
                    "mensagem": message.content,
                },
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        self.recordFulfilment(message_id, judgement.fulfilled)
        if not judgement.fulfilled:
            self.note_topic(message_id, objective, evidences)
        self.add(Goal("objective_judged", judgement.fulfilled))

    def note_topic(self, message_id, objective, evidences) -> None:
        """Guarda como crença se a resposta estava no assunto: a relevância é cálculo do código."""
        evidence = next(e for e in evidences if e.message.id == message_id)
        relevance = relevance_to_objective(
            (*evidence.target_concepts, *evidence.target_relations), objective.targets
        )
        self.rm(Belief("answer_topic", Any))
        topic = "off_topic" if is_off_topic(relevance) else "on_topic"
        self.add(Belief("answer_topic", topic, adds_event=False))

    @pl(failure, Goal("judge_fulfilment", Any))
    def answer_not_judged(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem julgamento: o LLM não devolveu uma saída válida.")

    @pl(gain, Goal("objective_judged", True), Belief("current_goal_id", Any, ENV_NAME))
    def close_fulfilled_objective(self, src, fulfilled, current_id) -> None:
        self.markObjectiveFulfilled(current_id)
        self.add(Goal("select_next_kolb_phase", "new_objective"))

    # Não cumpriu: no assunto o tutor insiste, fora do assunto reorienta; ao chegar no limiar, decompõe

    @pl(gain, Goal("objective_judged", False), Belief("answer_topic", "on_topic"))
    def insist_on_current_objective(self, src, fulfilled) -> None:
        attempts = self.incrementInsistance()
        self.resetOfftopic()
        if attempts >= INSISTANCE_THRESHOLD:
            self.add(Goal("decompose_objective", "insist"))
        else:
            self.add(Goal("request_speech", "insist"), instant=False)

    @pl(gain, Goal("objective_judged", False), Belief("answer_topic", "off_topic"))
    def reorient_to_current_objective(self, src, fulfilled) -> None:
        strays = self.incrementOfftopic()
        if strays >= OFFTOPIC_N:
            self.add(Goal("decompose_objective", "reorient"))
        else:
            self.add(Goal("request_speech", "reorient"), instant=False)

    # Decomposição: a lacuna vem da última mensagem (insistência) ou do objetivo atual (fora do assunto)

    @staticmethod
    def gap_targets(reason, objective, evidences):
        if reason == "insist":
            last = evidences[-1]
            return (*last.target_concepts, *last.target_relations)
        return objective.targets

    @staticmethod
    def describe(target) -> str:
        if isinstance(target, Relation):
            return f"{target.concept_a.label} {target.type.replace('_', ' ')} {target.concept_b.label}"
        return target.label

    @pl(
        gain,
        Goal("decompose_objective", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("evidences", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
        ],
    )
    def decompose_objective(self, src, reason, objective, evidences, messages) -> None:
        gap = lacuna(self.gap_targets(reason, objective, evidences))
        if not gap:
            self.add(Goal("request_speech", "confirm"), instant=False)
            return
        room = 4 - len(objective.children)
        if objective.depth >= MAX_DEPTH or room <= 0:
            raise ActionFailed("no_room_for_reinforcement")
        student = [m for m in messages if m.role == "User"]
        labels = [self.describe(target) for target in gap]
        try:
            chosen = self.llm.ask(
                CallPoint.L6,
                LacunaPhasesOutput,
                message_id=student[-1].id,
                prompt_name=LACUNA_PROMPT,
                version=LACUNA_PROMPT_VERSION,
                variables={
                    "lacuna": "\n".join(f"- {label}" for label in labels),
                    "mensagem": student[-1].content,
                },
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        concepts = [t for t in gap if not isinstance(t, Relation)]
        relations = [t for t in gap if isinstance(t, Relation)]
        try:
            reinforcements = [
                self.createObjective(
                    f"Reforçar ({phase}): {'; '.join(labels)}",
                    phase,
                    parent=objective,
                    target_concepts=concepts,
                    target_relations=relations,
                    kind="reinforcement",
                )
                for phase in chosen.phases[:room]
            ]
        except ValueError as error:
            raise ActionFailed(str(error)) from error
        self.setCurrentObjective(reinforcements[0])
        self.add(Goal("request_reinforcement"), instant=False)

    @pl(failure, Goal("decompose_objective", Any))
    def decomposition_not_made(self, src, reason) -> None:
        self.print("Sem decomposição: o tutor continua no mesmo objetivo.")
        self.add(Goal("request_speech", reason), instant=False)

    @pl(
        gain,
        Goal("request_reinforcement"),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_reinforcement(self, src, current, messages) -> None:
        request = build_compose_request("reinforce", current, messages, focus=current.description)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    # Fechamento da lacuna: o LLM diz quais reforços abertos a resposta cumpre

    @pl(
        gain,
        Goal("judge_reinforcements", Any),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def judge_reinforcements(self, src, message_id, current, messages) -> None:
        message = next(m for m in messages if m.id == message_id)
        open_reinforcements = [c for c in current.parent.children if self.is_open_reinforcement(c)]
        try:
            judgement = self.llm.ask(
                CallPoint.L5,
                reinforcement_fulfilment_form(
                    message.content, open_objective_ids=[c.id for c in open_reinforcements]
                ),
                message_id=message_id,
                prompt_name=REINFORCEMENT_PROMPT,
                version=REINFORCEMENT_PROMPT_VERSION,
                variables={
                    "reforcos": "\n".join(
                        f"- {c.id} ({c.kolb_phase}): {c.description}" for c in open_reinforcements
                    ),
                    "mensagem": message.content,
                },
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        self.recordFulfilment(message_id, bool(judgement.fulfilled_ids))
        for objective_id in judgement.fulfilled_ids:
            self.markObjectiveFulfilled(objective_id)
        self.add(Goal("reinforcements_judged", message_id))

    @staticmethod
    def is_open_reinforcement(objective) -> bool:
        return objective.kind == "reinforcement" and objective.is_open

    @pl(failure, Goal("judge_reinforcements", Any))
    def reinforcements_not_judged(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem julgamento dos reforços: o LLM não devolveu uma saída válida.")

    @pl(gain, Goal("reinforcements_judged", Any), Belief("current_goal", Any, ENV_NAME))
    def continue_reinforcements(self, src, message_id, current) -> None:
        # Os reforços cumpridos já foram encerrados: o próximo aberto é o próximo a trabalhar.
        pending = [c for c in current.parent.children if self.is_open_reinforcement(c)]
        if pending:
            self.setCurrentObjective(pending[0])
            self.add(Goal("request_reinforcement"), instant=False)
        else:
            # A lacuna fechou: de volta ao objetivo pai, na fase em que estava.
            self.returnToParentObjective()
            self.add(Goal("request_speech", "new_objective"), instant=False)

    @pl(failure, Goal("reinforcements_judged", Any))
    def reinforcements_not_continued(self, src, message_id) -> None:
        self.print("Não foi possível voltar ao objetivo pai depois dos reforços.")

    # Select next Kolb Phase

    @pl(
        gain,
        Goal("select_next_kolb_phase", Any),
        Belief("current_goal_kind", "clarification", ENV_NAME),
    )
    def return_from_clarification(self, src, kind) -> None:
        self.return_to_parent(kind)

    @pl(
        gain,
        Goal("select_next_kolb_phase", Any),
        Belief("current_goal_kind", "load_relief", ENV_NAME),
    )
    def return_from_load_relief(self, src, kind) -> None:
        self.return_to_parent(kind)

    def return_to_parent(self, kind) -> None:
        self.returnToParentObjective()
        self.add(Goal("request_speech", kind), instant=False)

    @pl(gain, Goal("select_next_kolb_phase", Any))
    def select_next_kolb_phase(self, src, kind) -> None:
        # kind diz por que a fase mudou: "skipped" (Objetivo pulado) ou "new_objective".
        self.selectNextKolbPhase()
        self.add(Goal("request_speech", kind), instant=False)

    @pl(failure, Goal("select_next_kolb_phase", Any))
    def no_next_kolb_phase(self, src, kind) -> None:
        # TODO: sem irmão aberto, subir na árvore para o próximo objetivo.
        self.print("Não há próxima fase aberta neste ramo.")


    @pl(
        gain,
        Goal("request_speech", Any),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_speech(self, src, kind, current, messages) -> None:
        request = build_compose_request(kind, current, messages)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    # Mensagem que não é resposta (L7): pergunta ou pedido, sem ligação com o Objetivo atual.
    # O ambiente anuncia cada evidência por um só caminho: Answer em evidence_to_judge, o resto em message_to_route.

    @pl(gain, Belief("message_to_route", Any, ENV_NAME))
    def message_to_route(self, src, message_id) -> None:
        self.add(Goal("route_message", message_id))

    @pl(
        gain,
        Goal("route_message", Any),
        [Belief("current_goal", Any, ENV_NAME), Belief("misconceptions", Any, ENV_NAME)],
    )
    def route_message(self, src, message_id, objective, misconceptions) -> None:
        self.clearMessageToRoute()
        if self.turn_goes_to_clarification(message_id, objective, misconceptions):
            return
        self.add(Goal("choose_free_facilitator", message_id))

    @pl(gain, Goal("route_message", Any), ~Belief("current_goal", Any, ENV_NAME))
    def route_message_without_objective(self, src, message_id) -> None:
        self.clearMessageToRoute()
        self.add(Goal("choose_free_facilitator", message_id))

    @pl(
        gain,
        Goal("choose_free_facilitator", Any),
        [Belief("messages", Any, ENV_NAME), Belief("subject", Any)],
    )
    def choose_free_facilitator(self, src, message_id, messages, subject) -> None:
        message = next(m for m in messages if m.id == message_id)
        try:
            choice = self.llm.ask(
                CallPoint.L7,
                FacilitatorChoiceOutput,
                message_id=message_id,
                prompt_name=FREE_FACILITATOR_PROMPT,
                version=FREE_FACILITATOR_PROMPT_VERSION,
                variables={"mensagem": message.content, "assunto": subject},
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        self.add(Goal("request_free_speech", choice.phase), instant=False)

    @pl(failure, Goal("choose_free_facilitator", Any))
    def no_free_facilitator(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem facilitador: o LLM não devolveu uma saída válida.")

    @pl(gain, Goal("request_free_speech", Any), Belief("messages", Any, ENV_NAME))
    def request_free_speech(self, src, phase, messages) -> None:
        request = build_compose_request("free", None, messages, phase=phase)
        self.send(f"Facilitator_{phase}", achieve, Goal("compose", (phase, request)))
