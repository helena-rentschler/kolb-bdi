from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME


class Communicator(Agent):
    """Recebe, registra, encaminha e apresenta mensagens. Não chama o LLM."""

    def __init__(self, agent_name: str = "Communicator") -> None:
        # Uma fala por vez: duas respostas próximas não escrevem juntas no ambiente.
        super().__init__(agent_name, max_intentions=1)

    @pl(gain, Belief("UI_started"))
    def initialize_system(self, src):
        self.add(Goal("prepare_welcoming_message"))

    @pl(gain, Goal("prepare_welcoming_message"))
    def prepare_welcoming_message(self, src) -> None:
        text = "Olá! O que você quer aprender hoje?"
        self.print(text)
        self.createMessage(text, "System")
        # TODO: liberar o chat para o usuário.

    # Mensagem do aluno: registra e decide para onde vai.

    @pl(gain, Belief("Message_received", Any))
    def register_message(self, src, text):
        message = self.createMessage(text, "User")
        self.rm(Belief("Message_received", text))
        self.add(Goal("route_message", (message.id, text)))

    @pl(gain, Goal("route_message", (Any, Any)), ~Belief("learning_intent", Any, ENV_NAME))
    def set_learning_intent(self, src, message):
        # Sessão ainda sem objetivo: a primeira mensagem é a intenção de aprendizagem.
        # O Tracker percebe env.learning_intent e cria o grafo de conhecimento.
        message_id, text = message
        self.setLearningIntent(text)

    @pl(gain, Goal("route_message", (Any, Any)), Belief("learning_intent", Any, ENV_NAME))
    def send_message_to_tracker(self, src, message, learning_intent):
        message_id, text = message
        self.send("Tracker", achieve, Goal("interpret_message", message_id))

    # Pedido de encerrar o Objetivo atual.

    @pl(gain, Belief("Finish_requested"))
    def finish_requested(self, src):
        # O Orchestrator percebe env.finish_request e marca o Objetivo atual como pulado.
        self.rm(Belief("Finish_requested"))
        self.setFinishRequest()

    @pl(gain, Belief("returned_message", Any))
    def send_returned_message(self, src, content) -> None:
        # TODO: encaminhar para a UI quando ela existir.
        self.rm(Belief("returned_message", content))
        self.print(content)
        self.createMessage(content, "System")

    @pl(gain, Belief("objective_updated", Any))
    def update_ui(self, src, objective) -> None:
        # TODO: notificar a UI sobre a mudança do objetivo.
        pass
