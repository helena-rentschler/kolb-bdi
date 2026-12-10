from string import Template

from maspy import *

from llm.compose import CLARIFICATION_PREFIX, ComposeRequest
from llm.ExampleBank import Example, ExampleBank, load_examples, load_neutral_examples
from llm.config import LLM_GENERATES_SUBJECT
from llm.forms import facilitator_form
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.QuestionPairs import format_pairs, load_pairs, pairs_for
from llm.safeguards import REPEATED, SpeechGuard, check_hint_states_a_fact, with_confirmation, repeats_recent, without_invented_numbers, without_repeated_recognition
from tools.check_test_case import TestCaseChecker, load_checker

PROMPT_VERSION = 7
ATTEMPTS = 2
"""Uma geração e, se a salvaguarda reprovar, uma nova; depois disso vale o exemplo do banco."""
FALLBACK_CANDIDATES = 3
QUESTION_PAIRS = 3
"""Quantos pares de pergunta ruim → boa vão no prompt."""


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
        generate_subject: bool = LLM_GENERATES_SUBJECT,
    ) -> None:
        # Um pedido por vez: duas falas próximas não competem pelo ambiente nem pelo LLM.
        super().__init__(f"Facilitator_{self.phase}", max_intentions=1)
        self.llm = llm
        self.question_pairs = load_pairs()
        if generate_subject:
            # Assunto gerado pelo LLM: o verificador e o banco são de outro assunto.
            self.guard = SpeechGuard(llm, None)
            self.bank = None
            self.examples = load_neutral_examples()
        else:
            self.guard = SpeechGuard(llm, checker or load_checker(subject))
            self.bank = bank
            self.examples = load_examples()

    def formulate(self, request: ComposeRequest) -> None:
        self.send("Communicator", tell, Belief("returned_message", self.safe_text(request)))

    def safe_text(self, request: ComposeRequest) -> str:
        correction = None
        only_repeated: str | None = None
        for attempt in range(1, ATTEMPTS + 1):
            try:
                parts = self.llm.ask(
                    CallPoint.L8,
                    facilitator_form(request.kind, request.phase),
                    message_id=request.turn_id,
                    prompt_name=f"facilitator_{request.phase.lower()}",
                    version=PROMPT_VERSION,
                    variables=request.prompt_variables(
                        correction=correction, properties=self._properties()
                    ) | {"exemplos": self._question_pairs(request)},
                )
                parts = with_confirmation(without_invented_numbers(parts, request.history), request.achieved)
                speech = without_repeated_recognition(parts, request.recent).to_output()
            except LLMError as error:
                self.print(f"LLM sem fala válida ({error}); usando um exemplo do banco.")
                break
            verdict = check_hint_states_a_fact(parts)
            if verdict.ok:
                verdict = self.guard.verify(speech, request)
            if verdict.ok:
                self.print(f"Fala aprovada ({request.kind}, tentativa {attempt}).")
                return speech.text
            self.print(f"Fala reprovada (tentativa {attempt}): {verdict.reason}")
            if verdict.reason == REPEATED:
                only_repeated = speech.text
            correction = verdict.reason
        if only_repeated is not None:
            self.print(f"Sem fala nova: usando a que só lembra uma fala recente ({request.kind}).")
            return only_repeated
        self.print(f"Sem fala aprovada: usando a fala reserva ({request.kind}).")
        return self.fallback_text(request)

    def fallback_text(self, request: ComposeRequest) -> str:
        candidates = self._candidates(request)
        fresh = [example for example in candidates if not repeats_recent(example.text, request.recent)]
        chosen = fresh or candidates
        if not chosen:
            raise ActionFailed(f"Sem exemplo no banco para {request.phase}/{request.kind}.")
        # Num esclarecimento a descrição é o equívoco, texto interno: o aluno não pode lê-lo.
        objective = (
            "a ideia que você trouxe"
            if request.objective.startswith(CLARIFICATION_PREFIX)
            else _as_task(request.objective)
        )
        return Template(chosen[0].text).safe_substitute(
            objetivo=objective, foco=_as_task(request.focus) if request.focus else objective
        )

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

    def _question_pairs(self, request: ComposeRequest) -> str:
        text = " ".join([request.objective, *(label for _, label in request.concepts)])
        return format_pairs(pairs_for(self.question_pairs, phase=request.phase, text=text, k=QUESTION_PAIRS))

    def _properties(self) -> str:
        if self.guard.checker is None:
            return ""
        return "; ".join(f"{s.name} ({', '.join(s.fields)}): {s.description}" for s in self.guard.checker.specs.values())

    def speech_failed(self, request: ComposeRequest) -> None:
        self.print(f"Sem fala para o pedido {request.kind} (turno {request.turn_id}).")


def _as_task(text: str) -> str:
    """O objetivo como trecho de frase: sem ponto final e com a primeira letra minúscula."""
    text = text.strip().rstrip(".")
    return text[:1].lower() + text[1:]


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
