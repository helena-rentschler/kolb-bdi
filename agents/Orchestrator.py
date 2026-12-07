from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.constants import MAX_DEPTH
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.compose import build_compose_request
from llm.forms import FacilitatorChoiceOutput, fulfilment_form

FULFILMENT_PROMPT = "fulfilment"
FULFILMENT_PROMPT_VERSION = 1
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

    # A ordem importa: o MASPY executa o primeiro plano aplicável, e este vem antes de judge_answer.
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
        self.add(Goal("relieve_load", message_id))

    @pl(gain, Goal("relieve_load", Any), Belief("current_goal", Any, ENV_NAME))
    def relieve_load(self, src, message_id, objective) -> None:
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
        self.setCurrentObjective(relief)
        self.add(Goal("request_speech", "relieve_load"), instant=False)

    @pl(failure, Goal("relieve_load", Any))
    def relief_not_created(self, src, message_id) -> None:
        self.add(Goal("judge_fulfilment", message_id))

    # Resposta do aluno: a Evidência criada pelo Tracker é julgada contra o Objetivo atual (L4)

    @pl(
        gain,
        Belief("evidence_to_judge", Any, ENV_NAME),
        Belief("current_goal", Any, ENV_NAME),
    )
    def judge_answer(self, src, message_id, objective) -> None:
        self.add(Goal("judge_fulfilment", message_id))

    @pl(
        gain,
        Goal("judge_fulfilment", Any),
        [Belief("current_goal", Any, ENV_NAME), Belief("messages", Any, ENV_NAME)],
    )
    def judge_fulfilment(self, src, message_id, objective, messages) -> None:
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
        self.add(Goal("objective_judged", judgement.fulfilled))

    @pl(failure, Goal("judge_fulfilment", Any))
    def answer_not_judged(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem julgamento: o LLM não devolveu uma saída válida.")

    @pl(gain, Goal("objective_judged", True), Belief("current_goal_id", Any, ENV_NAME))
    def close_fulfilled_objective(self, src, fulfilled, current_id) -> None:
        self.markObjectiveFulfilled(current_id)
        self.add(Goal("select_next_kolb_phase", "new_objective"))

    @pl(gain, Goal("objective_judged", False))
    def insist_on_current_objective(self, src, fulfilled) -> None:
        # TODO (KAN-23): decidir entre insistir, reorientar e decompor.
        self.add(Goal("request_speech", "insist"), instant=False)

    # Select next Kolb Phase

    @pl(
        gain,
        Goal("select_next_kolb_phase", Any),
        Belief("current_goal_kind", "load_relief", ENV_NAME),
    )
    def return_from_load_relief(self, src, kind) -> None:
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

    # Mensagem que não é resposta (L7): pergunta ou pedido, sem ligação com o Objetivo atual

    @pl(gain, Belief("evidences", Any, ENV_NAME))
    def route_new_evidence(self, src, evidences) -> None:
        # A lista também muda quando uma evidência é julgada; cada mensagem é encaminhada uma vez.
        if not evidences:
            return
        message_id, message_type = evidences[-1].message.id, evidences[-1].type.value
        if self.has(Belief("message_routed", message_id)):
            return
        self.add(Belief("message_routed", message_id, adds_event=False))
        self.add(Goal("handle_message", (message_id, message_type)))

    @pl(gain, Goal("handle_message", (Any, "Question")))
    def handle_question(self, src, message) -> None:
        message_id, _ = message
        self.add(Goal("choose_free_facilitator", message_id))

    @pl(gain, Goal("handle_message", (Any, "Request_example")))
    def handle_example_request(self, src, message) -> None:
        message_id, _ = message
        self.add(Goal("choose_free_facilitator", message_id))

    @pl(gain, Goal("handle_message", (Any, "Request_help")))
    def handle_help_request(self, src, message) -> None:
        message_id, _ = message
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
