from maspy import *

from llm.compose import ComposeRequest
from llm.ExampleBank import Example, ExampleBank, load_examples
from llm.forms import facilitator_form
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.safeguards import SpeechGuard, repeats_recent
from tools.check_test_case import TestCaseChecker, load_checker

PROMPT_VERSION = 1
ATTEMPTS = 2
"""Uma geração e, se a salvaguarda reprovar, uma nova; depois disso vale o exemplo do banco."""
FALLBACK_CANDIDATES = 3


class Facilitator(Agent):
    """Redige a fala da fase de Kolb a pedido do Orchestrator (L8).

    Cada fase tem a sua subclasse, e só ela tem o plano de `compose` da fase: o gatilho
    leva a fase, então um pedido de outra fase não encontra plano aqui. Os planos ficam
    nas subclasses porque o `@pl` registra o plano na classe em que é escrito.

    Nenhuma fala sai sem passar pelas salvaguardas. Se o LLM falha ou reprova duas vezes,
    a fala é um exemplo do banco de intervenções para a fase e o `kind` do pedido.
    """

    phase: str

    def __init__(
        self,
        llm: LLMClient,
        *,
        subject: str = "fracoes",
        checker: TestCaseChecker | None = None,
        bank: ExampleBank | None = None,
    ) -> None:
        # Um pedido por vez: duas falas próximas não competem pelo ambiente nem pelo LLM.
        super().__init__(f"Facilitator_{self.phase}", max_intentions=1)
        self.llm = llm
        self.guard = SpeechGuard(llm, checker or load_checker(subject))
        self.bank = bank
        self.examples = load_examples()

    def formulate(self, request: ComposeRequest) -> None:
        self.send("Communicator", tell, Belief("returned_message", self.safe_text(request)))

    def safe_text(self, request: ComposeRequest) -> str:
        correction = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                speech = self.llm.ask(
                    CallPoint.L8,
                    facilitator_form(request.kind, request.phase),
                    message_id=request.turn_id,
                    prompt_name=f"facilitator_{request.phase.lower()}",
                    version=PROMPT_VERSION,
                    variables=request.prompt_variables(
                        correction=correction, properties=self._properties()
                    ),
                )
            except LLMError as error:
                self.print(f"LLM sem fala válida ({error}); usando um exemplo do banco.")
                break
            verdict = self.guard.verify(speech, request)
            if verdict.ok:
                return speech.text
            self.print(f"Fala reprovada (tentativa {attempt}): {verdict.reason}")
            correction = verdict.reason
        return self.fallback_text(request)

    def fallback_text(self, request: ComposeRequest) -> str:
        candidates = self._candidates(request)
        fresh = [example for example in candidates if not repeats_recent(example.text, request.recent)]
        chosen = fresh or candidates
        if not chosen:
            raise ActionFailed(f"Sem exemplo no banco para {request.phase}/{request.kind}.")
        return chosen[0].text

    def _candidates(self, request: ComposeRequest) -> list[Example]:
        if self.bank is not None:
            try:
                return self.bank.search(
                    request.objective, phase=request.phase, kind=request.kind, k=FALLBACK_CANDIDATES
                )
            except LLMError as error:
                self.print(f"Busca no banco falhou ({error}); lendo os exemplos direto.")
        return [
            example for example in self.examples
            if example.phase == request.phase and example.kind == request.kind
        ]

    def _properties(self) -> str:
        return "; ".join(f"{s.name} ({', '.join(s.fields)}): {s.description}" for s in self.guard.checker.specs.values())

    def speech_failed(self, request: ComposeRequest) -> None:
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
