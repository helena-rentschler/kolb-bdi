from threading import Lock

from maspy import *

from cognitive_environment.assessment import (
    is_off_topic,
    lacuna,
    most_relevant_misconception,
    quote_touches_objective,
    relevance_to_objective,
)
from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.constants import (
    INSISTANCE_THRESHOLD,
    MAX_ATTEMPTS_PER_OBJECTIVE,
    MAX_DEPTH,
    OFFTOPIC_N,
)
from cognitive_environment.KnowledgeGraph import Relation
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.compose import CLARIFICATION_PREFIX, build_compose_request, new_concept
from llm.forms import (
    FacilitatorChoiceOutput,
    LacunaPhasesOutput,
    fulfilment_form,
    objective_tree_form,
    reinforcement_fulfilment_form,
)
from llm.safeguards import similarity

FULFILMENT_PROMPT = "fulfilment"
FULFILMENT_PROMPT_VERSION = 3
LACUNA_PROMPT = "lacuna_phases"
LACUNA_PROMPT_VERSION = 2
REINFORCEMENT_PROMPT = "reinforcement_fulfilment"
REINFORCEMENT_PROMPT_VERSION = 1
FREE_FACILITATOR_PROMPT = "free_facilitator"
FREE_FACILITATOR_PROMPT_VERSION = 1
OBJECTIVE_TREE_PROMPT = "objective_tree"
OBJECTIVE_TREE_PROMPT_VERSION = 5
SUBJECT_FAILED = (
    "Não consegui montar uma trilha para esse assunto. "
    "Pode me dizer de novo o que quer aprender, com outras palavras?"
)
TRAIL_DONE = (
    "Isso mesmo! Com isso você passou por todas as partes da trilha de hoje. "
    "Você pode rever a trilha e o que aprendeu na tela."
)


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

    # Início da sessão: a árvore vem do assunto escrito à mão ou do LLM (L2), conforme o grafo

    @pl(gain, Belief("knowledge_graph_ready", Any, ENV_NAME))
    def start_objective_tree(self, src, ready) -> None:
        self.add(Goal("build_objective_tree"))

    @pl(
        gain,
        Goal("build_objective_tree"),
        [Belief("knowledge_graph_source", "llm", ENV_NAME), Belief("knowledge_graph", Any, ENV_NAME), Belief("learning_intent", Any, ENV_NAME)],
    )
    def build_objective_tree(self, src, graph, learning_intent) -> None:
        self.loadObjectiveTree(self.ask_objective_tree(graph, learning_intent))
        self.add(Goal("select_first_objective"))

    @pl(gain, Goal("build_objective_tree"), Belief("subject", Any))
    def load_subject_objective_tree(self, src, subject) -> None:
        # O grafo escrito à mão do assunto tem a sua árvore escrita à mão.
        self.loadObjectiveTree(load_mock(subject, "objective_tree"))
        self.add(Goal("select_first_objective"))

    @pl(failure, Goal("build_objective_tree"))
    def objective_tree_failed(self, src) -> None:
        self.print("L2 falhou: sem árvore de objetivos; o aluno vai dizer o assunto de novo.")
        self.add(Goal("restart_subject"))

    @pl(gain, Goal("restart_subject"))
    def restart_subject(self, src) -> None:
        # O aluno vê o aviso e a próxima mensagem dele vira a nova intenção de aprendizagem.
        self.restartSubject()
        self.send("Communicator", tell, Belief("returned_message", SUBJECT_FAILED))

    def ask_objective_tree(self, graph, learning_intent) -> dict:
        concepts, relations = graph.concepts, graph.relations
        form = objective_tree_form(
            concept_ids=[c.id for c in concepts], relation_ids=[r.id for r in relations]
        )
        try:
            output = self.llm.ask(
                CallPoint.L2,
                form,
                message_id=0,
                prompt_name=OBJECTIVE_TREE_PROMPT,
                version=OBJECTIVE_TREE_PROMPT_VERSION,
                variables={
                    "intencao": learning_intent,
                    "conceitos": "\n".join(f"- {c.id}: {c.label}" for c in concepts),
                    "relacoes": "\n".join(
                        f"- {r.id}: {r.concept_a.label} {r.type} {r.concept_b.label}"
                        for r in relations
                    ),
                },
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        return output.model_dump()

    @pl(gain, Goal("select_first_objective"))
    def select_first_objective(self, src) -> None:
        # O primeiro objetivo é sempre o da fase EC.
        self.selectFirstObjective()
        self.add(Goal("request_speech", "new_objective"), instant=False)

    @pl(failure, Goal("select_first_objective"))
    def no_first_objective(self, src) -> None:
        self.print("A árvore não tem objetivo aberto no ramo EC; o aluno vai dizer o assunto de novo.")
        self.add(Goal("restart_subject"))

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

    @pl(
        gain,
        Goal("relieve_load", (Any, Any)),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def relieve_load(self, src, turn, objective, messages) -> None:
        if not self.can_relieve(objective):
            raise ActionFailed("no_room_for_load_relief")
        # O CA explica o conceito mais importante que a conversa ainda não trouxe; o aluno diz
        # com as palavras dele (é o que o juiz cobra depois).
        concept = new_concept(objective, messages)
        focus = concept.split(":", 1)[0].strip() if concept else "a ideia do objetivo"
        try:
            relief = self.createObjective(
                LOAD_RELIEF_TASK.format(foco=focus),
                "CA",
                parent=objective,
                target_concepts=objective.target_concepts,
                target_relations=objective.target_relations,
                kind="load_relief",
            )
        except ValueError as error:
            raise ActionFailed(str(error)) from error
        self.print(f"Carga cognitiva acima do limiar: o CA explica {focus!r} de forma simples.")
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
        # Um esclarecimento não abre outro dentro dele: a resposta vai para o juiz (L4).
        if objective.kind == "clarification" or objective.depth >= MAX_DEPTH or len(objective.children) >= 4:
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
        # Um esclarecimento pulado não reabre para o mesmo equívoco no mesmo objetivo: a resposta
        # vai ao juiz, e o caminho normal (insistir, pista, decompor pela lacuna) segue dali.
        return objective.misconception is misconception or any(
            child.misconception is misconception and (child.is_open or child.status == "skipped")
            for child in objective.children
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
                    f"{CLARIFICATION_PREFIX}{misconception.description}",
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
            Belief("insistance_counter", Any, ENV_NAME),
            Belief("offtopic_counter", Any, ENV_NAME),
        ],
    )
    def judge_fulfilment(self, src, message_id, objective, messages, evidences, insistance, offtopic) -> None:
        judgement = self.ask_fulfilment(message_id, objective, messages)
        self.recordFulfilment(message_id, judgement.fulfilled)
        self.rm(Belief("last_judged", Any))
        self.add(Belief("last_judged", message_id, adds_event=False))
        if not judgement.fulfilled:
            self.note_topic(message_id, objective, evidences, judgement.quote)
            self.note_missing_part(own_missing_part(judgement.missing, objective.description))
            self.note_failure_response(message_id, objective, evidences, insistance + 1, offtopic + 1)
        self.add(Goal("objective_judged", judgement.fulfilled))

    def ask_fulfilment(self, message_id, objective, messages):
        message = next(m for m in messages if m.id == message_id)
        try:
            judgement = self.llm.ask(
                CallPoint.L4,
                fulfilment_form(message.content),
                message_id=message_id,
                prompt_name=FULFILMENT_PROMPT,
                version=FULFILMENT_PROMPT_VERSION,
                variables={
                    "objetivo": what_to_show(objective),
                    "fase": objective.kolb_phase,
                    "mensagem": message.content,
                },
            )
        except (LLMError, ValueError, KeyError) as error:
            # ValueError/KeyError: prompt que não monta (ex.: "$" solto); sem isso o tutor ficava mudo.
            raise ActionFailed(str(error)) from error
        verdict = "cumpriu" if judgement.fulfilled else "não cumpriu"
        self.print(
            f"Juiz (L4), mensagem {message_id}, objetivo {objective.id}: {verdict} — "
            f"trecho {judgement.quote!r}, falta {judgement.missing!r}"
        )
        return judgement

    def note_topic(self, message_id, objective, evidences, quote: str = "") -> None:
        """Guarda como crença se a resposta estava no assunto: a relevância é cálculo do código.

        Um trecho citado pelo juiz como o mais próximo do objetivo mantém a resposta no assunto,
        mesmo quando o L3 não marcou conceito (antes, "20% de 50 nao eh 20?" virava "reorientar"),
        mas só se o trecho tocar o objetivo: o juiz também cita "qual o melhor time de futebol?"."""
        evidence = next(e for e in evidences if e.message.id == message_id)
        relevance = relevance_to_objective(
            (*evidence.target_concepts, *evidence.target_relations), objective.targets
        )
        self.rm(Belief("answer_topic", Any))
        quoted = quote.strip() and quote_touches_objective(quote, what_to_show(objective))
        topic = "off_topic" if is_off_topic(relevance) and not quoted else "on_topic"
        self.add(Belief("answer_topic", topic, adds_event=False))

    def note_missing_part(self, missing: str) -> None:
        """Guarda o que faltou numa resposta certa mas incompleta, para o tutor aprofundar."""
        self.rm(Belief("missing_part", Any))
        if missing.strip():
            self.add(Belief("missing_part", missing.strip(), adds_event=False))

    def answered_on_topic(self) -> bool:
        topic = self.get(Belief("answer_topic", Any), ck_src=False)
        return topic is not None and topic.values == "on_topic"

    def note_failure_response(self, message_id, objective, evidences, attempts: int, offtopic: int) -> None:
        """Guarda como crença o que fazer com a resposta que não cumpriu o objetivo.

        No assunto: insistir, depois uma pista (do CA) e, no teto de tentativas, decompor pela
        lacuna. Fora do assunto: reorientar e, depois de OFFTOPIC_N seguidas, decompor pela lacuna
        do próprio objetivo. Sem lacuna, uma pergunta de confirmação (uma vez por objetivo); sem
        como decompor (já decomposto, subobjetivo ou já confirmado), pular o objetivo."""
        missing = self.get(Belief("missing_part", Any), ck_src=False) is not None
        if self.answered_on_topic():
            if attempts >= MAX_ATTEMPTS_PER_OBJECTIVE:
                response = self.lacuna_response(lacuna_of(message_id, objective, evidences), objective, "skip", "insist")
            elif missing:
                response = "deepen"
            elif attempts >= INSISTANCE_THRESHOLD:
                response = "hint"
            else:
                response = "insist"
        elif offtopic >= OFFTOPIC_N:
            # Diagrama: sem como decompor, o objetivo é pulado (antes, reorientava sem fim).
            response = self.lacuna_response(lacuna(objective.targets), objective, "skip", "reorient")
        else:
            response = "deepen" if missing else "reorient"
        self.rm(Belief("failure_response", Any))
        self.add(Belief("failure_response", response, adds_event=False))

    def lacuna_response(self, targets, objective, otherwise: str, reason: str) -> str:
        """Decompor quando há lacuna; sem ela, confirmar uma vez; sem como decompor, `otherwise`."""
        if (
            objective.kind != "normal"
            or any(c.kind == "reinforcement" for c in objective.children)
            or objective.depth >= MAX_DEPTH
            or len(objective.children) >= 4
        ):
            return otherwise
        if targets:
            # A lacuna sai da mensagem (no assunto, "insist") ou do próprio objetivo ("reorient").
            self.rm(Belief("decomposition_reason", Any))
            self.add(Belief("decomposition_reason", reason, adds_event=False))
            return "decompose"
        if self.get(Belief("confirmed", objective.id), ck_src=False) is not None:
            return otherwise
        return "confirm"

    @pl(failure, Goal("judge_fulfilment", Any))
    def answer_not_judged(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem julgamento: o LLM não devolveu uma saída válida. Insistindo.")
        # Sem veredito o objetivo segue aberto, mas o aluno não pode ficar sem resposta.
        self.add(Goal("request_speech", "insist"), instant=False)

    # Cumpriu. Alívio de carga e esclarecimento são desvios: a resposta que os cumpre muitas vezes
    # já responde também o objetivo de origem, e o mesmo L4 julga a origem.

    @pl(
        gain,
        Goal("objective_judged", True),
        [Belief("current_goal", Any, ENV_NAME), Belief("last_judged", Any)],
    )
    def close_fulfilled_objective(self, src, fulfilled, current, message_id) -> None:
        parent = current.parent
        if current.kind not in DETOUR_KINDS or parent is None or not parent.is_open:
            self.close_and_move_on(current)
            return
        self.print(f"Desvio {current.id} cumprido: julgando a mesma resposta no objetivo de origem {parent.id}.")
        self.add(Belief("just_achieved", what_was_achieved(current), adds_event=False))
        self.markObjectiveFulfilled(current.id)
        self.setCurrentObjective(parent)
        # A origem vai no Goal: a crença current_goal só muda no próximo ciclo de percepção.
        self.add(Goal("judge_origin", (message_id, parent)))

    @pl(gain, Goal("judge_origin", (Any, Any)), Belief("messages", Any, ENV_NAME))
    def judge_origin(self, src, judged, messages) -> None:
        message_id, origin = judged
        judgement = self.ask_fulfilment(message_id, origin, messages)
        if judgement.fulfilled:
            self.rm(Belief("just_achieved", Any))
            self.close_and_move_on(origin)
            return
        # Não cumpriu a origem: ela volta, e a fala confirma o desvio antes de retomá-la.
        self.add(Goal("request_speech", "new_objective"), instant=False)

    @pl(failure, Goal("judge_origin", (Any, Any)))
    def origin_not_judged(self, src, judged) -> None:
        self.print(f"Objetivo de origem sem julgamento na mensagem {judged[0]}: retomando-o.")
        self.add(Goal("request_speech", "new_objective"), instant=False)

    def close_and_move_on(self, current) -> None:
        self.print(f"Objetivo {current.id} cumprido: próxima fase.")
        # A próxima fala confirma o acerto antes de abrir o objetivo seguinte.
        self.add(Belief("just_achieved", what_was_achieved(current), adds_event=False))
        self.markObjectiveFulfilled(current.id)
        self.add(Goal("select_next_kolb_phase", "new_objective"))

    # Não cumpriu: a resposta já foi escolhida em `note_failure_response`

    @pl(gain, Goal("objective_judged", False), Belief("failure_response", "decompose"))
    def decompose_on_lacuna(self, src, fulfilled) -> None:
        self.print("Lacuna conhecida: decompor em subobjetivos de reforço.")
        if self.answered_on_topic():
            self.incrementInsistance()
        self.add(Goal("decompose_objective", "lacuna"))

    @pl(
        gain,
        Goal("objective_judged", False),
        [Belief("failure_response", "confirm"), Belief("current_goal_id", Any, ENV_NAME)],
    )
    def confirm_on_same_phase(self, src, fulfilled, current_id) -> None:
        # Lacuna vazia: ainda não se sabe o ponto fraco. A pergunta de confirmação, na mesma fase,
        # junta evidência (sobe a confiança); só se decompõe quando a lacuna tiver confiança.
        self.print("Sem lacuna conhecida: pergunta de confirmação na mesma fase.")
        self.add(Belief("confirmed", current_id, adds_event=False))
        if self.answered_on_topic():
            self.incrementInsistance()
        self.resetOfftopic()
        self.add(Goal("request_speech", "confirm"), instant=False)

    @pl(
        gain,
        Goal("objective_judged", False),
        [Belief("failure_response", "skip"), Belief("current_goal_id", Any, ENV_NAME)],
    )
    def move_on_after_attempts(self, src, fulfilled, current_id) -> None:
        self.print(f"Objetivo {current_id} sem cumprir e sem como decompor: seguindo para a próxima fase.")
        self.markObjectiveSkipped(current_id)
        self.add(Goal("select_next_kolb_phase", "new_objective"))

    @pl(
        gain,
        Goal("objective_judged", False),
        [Belief("failure_response", "deepen"), Belief("missing_part", Any)],
    )
    def deepen_current_objective(self, src, fulfilled, missing) -> None:
        self.print(f"Resposta incompleta: aprofundar (falta {missing!r}).")
        self.incrementInsistance()
        self.resetOfftopic()
        self.add(Goal("request_focused_speech", ("deepen", missing)), instant=False)

    @pl(gain, Goal("objective_judged", False), Belief("failure_response", "hint"))
    def give_a_hint_on_current_objective(self, src, fulfilled) -> None:
        self.print("No assunto, sem cumprir de novo: o CA dá uma pista (relieve_load).")
        self.incrementInsistance()
        self.resetOfftopic()
        self.add(Goal("request_speech", "relieve_load"), instant=False)

    @pl(gain, Goal("objective_judged", False), Belief("failure_response", "insist"))
    def insist_on_current_objective(self, src, fulfilled) -> None:
        self.print("No assunto, sem cumprir: insistir.")
        self.incrementInsistance()
        self.resetOfftopic()
        self.add(Goal("request_speech", "insist"), instant=False)

    @pl(gain, Goal("objective_judged", False), Belief("failure_response", "reorient"))
    def reorient_to_current_objective(self, src, fulfilled) -> None:
        self.print("Fora do assunto (nenhum conceito do objetivo na mensagem): reorientar.")
        self.incrementOfftopic()
        self.add(Goal("request_speech", "reorient"), instant=False)

    # Decomposição: a lacuna vem da última mensagem (no assunto) ou do objetivo atual (fora do assunto)

    @pl(
        gain,
        Goal("decompose_objective", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("evidences", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
            Belief("decomposition_reason", Any),
            Belief("last_judged", Any),
        ],
    )
    def decompose_objective(self, src, _, objective, evidences, messages, reason, message_id) -> None:
        gap = lacuna_of(message_id, objective, evidences) if reason == "insist" else lacuna(objective.targets)
        if not gap:
            raise ActionFailed("empty_lacuna")
        room = 4 - len(objective.children)
        if objective.depth >= MAX_DEPTH or room <= 0:
            raise ActionFailed("no_room_for_reinforcement")
        concepts = [t for t in gap if not isinstance(t, Relation)]
        relations = [t for t in gap if isinstance(t, Relation)]
        # O foco são os conceitos; uma relação só quando a lacuna é apenas uma ligação fraca.
        focus = " e ".join(target_label(t) for t in (concepts or relations))
        student = [m.content for m in messages if m.role == "User"][-3:]
        try:
            chosen = self.llm.ask(
                CallPoint.L6,
                LacunaPhasesOutput,
                message_id=message_id,
                prompt_name=LACUNA_PROMPT,
                version=LACUNA_PROMPT_VERSION,
                variables={
                    "objetivo": objective.description,
                    "lacuna": "\n".join(f"- {target_label(t)}" for t in gap),
                    "mensagens": "\n".join(f"- {m}" for m in student),
                    "mensagem": student[-1] if student else "",
                },
            )
        except (LLMError, ValueError, KeyError) as error:
            raise ActionFailed(str(error)) from error
        self.print(f"Lacuna {focus!r}: reforço nas fases {chosen.phases}.")
        try:
            reinforcements = [
                self.createObjective(
                    REINFORCEMENT_TASKS[phase].format(foco=focus),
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

    @pl(failure, Goal("decompose_objective", Any), Belief("current_goal_id", Any, ENV_NAME))
    def decomposition_not_made(self, src, reason, current_id) -> None:
        self.print("Decomposição falhou (L6 sem fases válidas): seguindo para a próxima fase.")
        self.markObjectiveSkipped(current_id)
        self.add(Goal("select_next_kolb_phase", "new_objective"))

    @pl(
        gain,
        Goal("request_reinforcement"),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_reinforcement(self, src, current, messages) -> None:
        request = build_compose_request("reinforce", current, messages, focus=current.description)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    # Fechamento da lacuna: o LLM diz quais reforços abertos a resposta cumpre (L5)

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
        except (LLMError, ValueError, KeyError) as error:
            raise ActionFailed(str(error)) from error
        self.recordFulfilment(message_id, bool(judgement.fulfilled_ids))
        for objective_id in judgement.fulfilled_ids:
            self.markObjectiveFulfilled(objective_id)
        self.add(Goal("reinforcements_judged", (message_id, bool(judgement.fulfilled_ids))))

    @staticmethod
    def is_open_reinforcement(objective) -> bool:
        return objective.kind == "reinforcement" and objective.is_open

    @pl(failure, Goal("judge_reinforcements", Any))
    def reinforcements_not_judged(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem julgamento dos reforços: o LLM não devolveu uma saída válida.")
        self.add(Goal("request_reinforcement"), instant=False)

    @pl(
        gain,
        Goal("reinforcements_judged", (Any, Any)),
        [Belief("current_goal", Any, ENV_NAME), Belief("insistance_counter", Any, ENV_NAME)],
    )
    def continue_reinforcements(self, src, judged, current, insistance) -> None:
        _, fulfilled_any = judged
        if not fulfilled_any:
            # Diagrama: a resposta não cumpriu nenhum reforço. Insiste na mesma fase até o limiar;
            # depois, o reforço é pulado e a sessão segue para o próximo (antes, repetia sem fim).
            if insistance < INSISTANCE_THRESHOLD:
                self.incrementInsistance()
                self.add(Goal("request_reinforcement"), instant=False)
                return
            self.print(f"Reforço {current.id} sem cumprir depois de {insistance + 1} respostas: pulando.")
            self.markObjectiveSkipped(current.id)
        self.move_to_next_reinforcement(current)

    def move_to_next_reinforcement(self, current) -> None:
        # Os reforços cumpridos ou pulados já foram encerrados: o próximo aberto é o próximo a trabalhar.
        pending = [c for c in current.parent.children if self.is_open_reinforcement(c)]
        if pending:
            self.setCurrentObjective(pending[0])
            self.add(Goal("request_reinforcement"), instant=False)
        else:
            # A lacuna fechou: de volta ao objetivo pai, na fase em que estava.
            self.returnToParentObjective()
            self.add(Goal("request_speech", "new_objective"), instant=False)

    @pl(failure, Goal("reinforcements_judged", (Any, Any)))
    def reinforcements_not_continued(self, src, judged) -> None:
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
        # O ambiente já sobe para o próximo ramo; falhar aqui é a trilha inteira encerrada.
        self.print("Trilha encerrada: não há objetivo aberto.")
        self.rm(Belief("just_achieved", Any))
        self.send("Communicator", tell, Belief("returned_message", TRAIL_DONE))

    # Pedido de fala ao Facilitator da fase

    @pl(
        gain,
        Goal("request_speech", "relieve_load"),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
        ],
    )
    def request_hint(self, src, kind, current, messages, misconceptions) -> None:
        # A pista mira a ideia errada que o aluno ainda sustenta, mesmo quando ela não abriu
        # esclarecimento: o grafo gerado nem sempre tem o fato que a desfaz.
        held = [m for m in misconceptions if m.active]
        focus = max(held, key=lambda m: m.messages[-1].id).description if held else None
        # Quem explica é o CA, em qualquer fase: a pista e o alívio de carga trazem conteúdo.
        request = build_compose_request(kind, current, messages, focus=focus, phase="CA")
        self.send("Facilitator_CA", achieve, Goal("compose", ("CA", request)))

    @pl(
        gain,
        Goal("request_speech", Any),
        [Belief("just_achieved", Any), Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_speech_after_achievement(self, src, kind, achieved, current, messages) -> None:
        self.rm(Belief("just_achieved", achieved))
        request = build_compose_request(kind, current, messages, achieved=achieved)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    @pl(
        gain,
        Goal("request_speech", Any),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_speech(self, src, kind, current, messages) -> None:
        request = build_compose_request(kind, current, messages)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    @pl(
        gain,
        Goal("request_focused_speech", (Any, Any)),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def request_focused_speech(self, src, kind_and_focus, current, messages) -> None:
        kind, focus = kind_and_focus
        request = build_compose_request(kind, current, messages, focus=focus)
        self.send(f"Facilitator_{request.phase}", achieve, Goal("compose", (request.phase, request)))

    # Mensagem que não é resposta (L7): pergunta ou pedido, sem ligação com o Objetivo atual.
    # O ambiente anuncia cada evidência por um só caminho: Answer em evidence_to_judge, o resto em message_to_route.

    @pl(gain, Belief("message_to_route", Any, ENV_NAME))
    def message_to_route(self, src, message_id) -> None:
        self.add(Goal("route_message", message_id))

    @pl(
        gain,
        Goal("route_message", Any),
        [
            Belief("current_goal", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
            Belief("evidences", Any, ENV_NAME),
        ],
    )
    def route_message(self, src, message_id, objective, misconceptions, evidences) -> None:
        self.clearMessageToRoute()
        if self.turn_goes_to_clarification(message_id, objective, misconceptions):
            return
        evidence = next((e for e in evidences if e.message.id == message_id), None)
        if evidence is not None and evidence.type.value == "Request_help":
            # Com um objetivo em andamento, "me dá uma dica?" pede uma pista sobre ele, não uma fala livre.
            self.print("Pedido de ajuda: o CA dá uma pista no objetivo atual (relieve_load).")
            self.add(Goal("request_speech", "relieve_load"), instant=False)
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


REINFORCEMENT_TASKS = {
    "EC": "Fazer um caso pequeno e concreto com {foco} e contar como fez",
    "OR": "Descrever o que aconteceu com {foco} nesse caso",
    "CA": "Explicar com as próprias palavras o que é {foco}",
    "EA": "Usar {foco} num caso novo e explicar a escolha",
}
"""O que cada subobjetivo de reforço pede, por fase; {foco} é a lacuna."""

DETOUR_KINDS = ("clarification", "load_relief")
"""Subobjetivos que desviam do objetivo de origem por um turno ou dois; reforços não entram:
eles são uma sequência de fases própria, fechada pelo L5."""

LOAD_RELIEF_TASK = "Explicar com as próprias palavras o que é {foco}"
"""O Subobjetivo de alívio de carga: o CA explica {foco} e o aluno diz com as palavras dele."""


def lacuna_of(message_id, objective, evidences) -> tuple:
    """A lacuna dos alvos da mensagem; sem ela (nenhum com confiança), a dos alvos do objetivo."""
    evidence = next((e for e in evidences if e.message.id == message_id), None)
    in_message = (*evidence.target_concepts, *evidence.target_relations) if evidence else ()
    return lacuna(in_message) or lacuna(objective.targets)


def target_label(target) -> str:
    """O nome curto do conceito, ou "a relação b" para uma relação."""
    if not isinstance(target, Relation):
        return target.label.split(":", 1)[0].strip()
    return f"{target_label(target.concept_a)} {target.type.replace('_', ' ')} {target_label(target.concept_b)}"


def what_was_achieved(objective) -> str:
    """O que a fala seguinte confirma. Num esclarecimento, a descrição é o equívoco: confirmá-la
    fazia o "Certo" elogiar outra coisa."""
    misconception = getattr(objective, "misconception", None)
    if objective.kind == "clarification" and misconception is not None:
        return "trocou por uma ideia certa a ideia errada de que " + misconception.description
    return objective.description


def what_to_show(objective) -> str:
    """O que o juiz (L4) cobra. Num esclarecimento, a descrição é o equívoco: cobrá-la fazia o juiz
    recusar a resposta certa e aceitar "eu não falei isso"."""
    misconception = getattr(objective, "misconception", None)
    if objective.kind == "clarification" and misconception is not None:
        return (
            "mostrar, com um caso concreto ou uma conta, uma ideia certa no lugar desta ideia errada: "
            + misconception.description
        )
    return objective.description


MISSING_IS_THE_OBJECTIVE = 0.6
"""Acima desta similaridade com o objetivo, o "falta" do juiz é o objetivo inteiro, não um pedaço."""


def own_missing_part(missing: str, objective: str) -> str:
    """O pedaço que falta, ou vazio quando o juiz só repetiu o objetivo (aí o tutor insiste)."""
    return "" if similarity(missing, objective) > MISSING_IS_THE_OBJECTIVE else missing
