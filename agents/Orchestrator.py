from maspy import *

from cognitive_environment.ObjectiveTree import Objective
from cognitive_environment.mock_data import load_mock


def first_open_leaf(objective: Objective) -> Objective:
    """Desce pelos primeiros filhos abertos até um objetivo sem filhos abertos."""
    for child in objective.children:
        if child.is_open:
            return first_open_leaf(child)
    return objective


class Orchestrator(Agent):
    """Gerencia a árvore de objetivos e decide a próxima intervenção."""

    def __init__(self, agent_name: str = "Orchestrator", subject: str = "bubble_sort") -> None:
        super().__init__(agent_name)
        self.subject = subject

    @pl(gain, Belief("knowledge_graph_ready", Any))
    def build_objective_tree(self, src, ready) -> None:
        # Por enquanto a árvore vem mockada em data/. Depois: L2, gerada pelo LLM.
        tree = self.loadObjectiveTree(load_mock(self.subject, "objective_tree"))
        # O primeiro objetivo é sempre o da fase EC.
        self.setCurrentObjective(first_open_leaf(tree.children[0]))
        # TODO: mandar o compose Goal (kind new_objective) ao Facilitator da fase EC.

    @pl(gain, Belief("finish_request", Any))
    def skip_current_objective(self, src, requested) -> None:
        tree = self.get(Belief("objective_tree", Any), ck_src=False).values
        current = self.get(Belief("current_goal", Any), ck_src=False).values
        self.clearFinishRequest()
        if current is None:
            return  # Ainda não há Objetivo atual para pular.
        self.markObjectiveSkipped(current)

        following = tree.next_open_sibling(current)
        if following is not None:
            # Select next Kolb Phase
            self.setCurrentObjective(first_open_leaf(following))
        # TODO: sem irmão aberto, subir na árvore; mandar o compose Goal (kind skipped).
