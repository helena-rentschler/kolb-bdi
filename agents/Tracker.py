from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.mock_data import load_mock


class Tracker(Agent):
    """Interpreta as mensagens do aluno e mantém o grafo de conhecimento."""

    def __init__(self, agent_name: str = "Tracker", subject: str = "bubble_sort") -> None:
        super().__init__(agent_name)
        self.add(Belief("subject", subject, adds_event=False))

    @pl(gain, Belief("learning_intent", Any, ENV_NAME), Belief("subject", Any))
    def start_knowledge_graph(self, src, learning_intent, subject) -> None:
        # Por enquanto o grafo vem mockado em data/. Depois: L1, gerado pelo LLM
        # a partir de learning_intent.
        self.loadKnowledgeGraph(load_mock(subject, "knowledge_graph"))

    @pl(gain, Goal("interpret_message", Any))
    def interpret_message(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} recebida de {src} para interpretar.")
        # TODO (L3): chamar o LLM uma vez, criar Evidence e Misconceptions
        # (createEvidence / createMisconception / reinforceMisconception),
        # atualizar os perfis e mandar analyse_evidence ao Orchestrator.
