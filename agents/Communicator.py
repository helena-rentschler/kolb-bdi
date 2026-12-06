from maspy import *


class Communicator(Agent):
    """Recebe, registra, encaminha e apresenta mensagens. Não chama o LLM."""

    def __init__(self, agent_name: str = "Communicator") -> None:
        super().__init__(agent_name)

    @pl(gain, Belief("UI_started"))
    def initialize_system(self, src):
        self.add(Goal("prepare_welcoming_message"))

    @pl(gain, Goal("prepare_welcoming_message"))
    def prepare_welcoming_message(self, src) -> None:
        text = "Olá! O que você quer aprender hoje?"
        print(text)
        self.createMessage(text, "System")
        # TODO: liberar o chat para o usuário.

    @pl(gain, Belief("Message_received", Any))
    def message_received(self, src, text):
        message = self.createMessage(text, "User")
        if self.get(Belief("learning_intent", Any), ck_src=False) is None:
            # Sessão ainda sem objetivo: a primeira mensagem é a intenção de aprendizagem.
            # O Tracker percebe env.learning_intent e cria o grafo de conhecimento.
            self.setLearningIntent(text)
        else:
            self.send("Tracker", achieve, Goal("interpret_message", message.id))

    @pl(gain, Belief("Finish_requested"))
    def finish_requested(self, src):
        # O Orchestrator percebe env.finish_request e marca o Objetivo atual como pulado.
        self.setFinishRequest()

    @pl(gain, Belief("returned_message", Any))
    def send_returned_message(self, src, content) -> None:
        # TODO: encaminhar a resposta retornada para a UI/usuário.
        pass

    @pl(gain, Belief("objective_updated", Any))
    def update_ui(self, src, objective) -> None:
        # TODO: notificar a UI sobre a mudança do objetivo.
        pass
