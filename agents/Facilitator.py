from maspy import *

from llm.compose import ComposeRequest
from llm.forms import facilitator_form
from llm.LLMClient import CallPoint, LLMClient, LLMError

PROMPT_VERSION = 1


class Facilitator(Agent):
    """Redige a fala da fase de Kolb a pedido do Orchestrator (L8).

    Cada fase tem a sua subclasse, e só ela tem o plano de `compose` da fase: o gatilho
    leva a fase, então um pedido de outra fase não encontra plano aqui. Os planos ficam
    nas subclasses porque o `@pl` registra o plano na classe em que é escrito.
    """

    phase: str

    def __init__(self, llm: LLMClient) -> None:
        # Um pedido por vez: duas falas próximas não competem pelo ambiente nem pelo LLM.
        super().__init__(f"Facilitator_{self.phase}", max_intentions=1)
        self.llm = llm

    def formulate(self, request: ComposeRequest) -> None:
        try:
            speech = self.llm.ask(
                CallPoint.L8,
                facilitator_form(request.kind, request.phase),
                message_id=request.turn_id,
                prompt_name=f"facilitator_{request.phase.lower()}",
                version=PROMPT_VERSION,
                variables=request.prompt_variables(),
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        self.send("Communicator", tell, Belief("returned_message", speech.text))

    def speech_failed(self, request: ComposeRequest) -> None:
        # TODO (KAN-27): sem fala válida, usar um exemplo do banco de intervenções.
        self.print(f"Sem fala para o pedido {request.kind} (turno {request.turn_id}).")


class FacilitatorEC(Facilitator):
    phase = "EC"

    @pl(gain, Goal("compose", ("EC", Any)))
    def compose(self, src, call) -> None:
        self.formulate(call[1])

    @pl(failure, Goal("compose", ("EC", Any)))
    def compose_failed(self, src, call) -> None:
        self.speech_failed(call[1])


class FacilitatorOR(Facilitator):
    phase = "OR"

    @pl(gain, Goal("compose", ("OR", Any)))
    def compose(self, src, call) -> None:
        self.formulate(call[1])

    @pl(failure, Goal("compose", ("OR", Any)))
    def compose_failed(self, src, call) -> None:
        self.speech_failed(call[1])


class FacilitatorCA(Facilitator):
    phase = "CA"

    @pl(gain, Goal("compose", ("CA", Any)))
    def compose(self, src, call) -> None:
        self.formulate(call[1])

    @pl(failure, Goal("compose", ("CA", Any)))
    def compose_failed(self, src, call) -> None:
        self.speech_failed(call[1])


class FacilitatorEA(Facilitator):
    phase = "EA"

    @pl(gain, Goal("compose", ("EA", Any)))
    def compose(self, src, call) -> None:
        self.formulate(call[1])

    @pl(failure, Goal("compose", ("EA", Any)))
    def compose_failed(self, src, call) -> None:
        self.speech_failed(call[1])
