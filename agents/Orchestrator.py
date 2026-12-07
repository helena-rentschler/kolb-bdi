from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.mock_data import load_mock
from llm.compose import build_compose_request


class Orchestrator(Agent):
    """Gerencia a árvore de objetivos e decide a próxima intervenção."""

    def __init__(self, agent_name: str = "Orchestrator", subject: str = "fracoes") -> None:
        super().__init__(agent_name)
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

    @pl(gain, Belief("finish_request", Any, ENV_NAME), Belief("current_goal", Any, ENV_NAME))
    def skip_current_objective(self, src, requested, current) -> None:
        self.markObjectiveSkipped(current)
        self.clearFinishRequest()
        self.add(Goal("select_next_kolb_phase", "skipped"))

    @pl(gain, Belief("finish_request", Any, ENV_NAME), ~Belief("current_goal", Any, ENV_NAME))
    def ignore_finish_request(self, src, requested) -> None:
        # Ainda não há Objetivo atual para pular.
        self.clearFinishRequest()

    # Select next Kolb Phase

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
