from maspy import *

from cognitive_environment.mock_data import load_mock


class Tracker(Agent):
    """Interpreta as mensagens do aluno e mantém o grafo de conhecimento."""

    def __init__(self, agent_name: str = "Tracker", subject: str = "bubble_sort") -> None:
        super().__init__(agent_name)
        self.subject = subject

    @pl(gain, Belief("learning_intent", Any))
    def start_knowledge_graph(self, src, learning_intent) -> None:
        # Por enquanto o grafo vem mockado em data/. Depois: L1, gerado pelo LLM
        # a partir de learning_intent.
        self.loadKnowledgeGraph(load_mock(self.subject, "knowledge_graph"))

    @pl(gain, Goal("interpret_message", Any))
    def interpret_message(self, src, message_id) -> None:
        # TODO (L3): chamar o LLM uma vez, criar Evidence e Misconceptions
        # (createEvidence / createMisconception / reinforceMisconception),
        # atualizar os perfis e mandar analyse_evidence ao Orchestrator.
        pass
