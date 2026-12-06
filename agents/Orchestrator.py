from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.mock_data import load_mock


class Orchestrator(Agent):
    """Gerencia a árvore de objetivos e decide a próxima intervenção."""

    def __init__(self, agent_name: str = "Orchestrator", subject: str = "bubble_sort") -> None:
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
        # TODO: mandar o compose Goal (kind new_objective) ao Facilitator da fase EC.

    # Pedido de encerrar o Objetivo atual (Objetivo pulado)

    @pl(gain, Belief("finish_request", Any, ENV_NAME), Belief("current_goal", Any, ENV_NAME))
    def skip_current_objective(self, src, requested, current) -> None:
        self.markObjectiveSkipped(current)
        self.clearFinishRequest()
        self.add(Goal("select_next_kolb_phase"))

    @pl(gain, Belief("finish_request", Any, ENV_NAME), ~Belief("current_goal", Any, ENV_NAME))
    def ignore_finish_request(self, src, requested) -> None:
        # Ainda não há Objetivo atual para pular.
        self.clearFinishRequest()

    # Select next Kolb Phase

    @pl(gain, Goal("select_next_kolb_phase"))
    def select_next_kolb_phase(self, src) -> None:
        self.selectNextKolbPhase()
        # TODO: mandar o compose Goal (kind skipped) ao Facilitator da nova fase.

    @pl(failure, Goal("select_next_kolb_phase"))
    def no_next_kolb_phase(self, src) -> None:
        # TODO: sem irmão aberto, subir na árvore para o próximo objetivo.
        self.print("Não há próxima fase aberta neste ramo.")
