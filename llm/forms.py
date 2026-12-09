"""Formulários de saída dos pontos L3 a L8, com os ids fechados a cada turno.

Os formulários com ids vêm de uma função `*_form`, que monta um modelo novo a partir do
estado do ambiente: o JSON Schema ganha os ids como `enum` e o código recusa qualquer
trecho (`quote`) que não esteja na mensagem do aluno. Uma saída recusada entra na
nova tentativa do `LLMClient.ask`. Todos os campos são obrigatórios.
"""

from collections.abc import Iterable
from typing import Annotated, ClassVar, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from cognitive_environment.Message import MessageType
from cognitive_environment.ObjectiveTree import KOLB_PHASES, KolbPhase

NEW_MISCONCEPTION = "new"

ComposeKind = Literal[
    "new_objective", "insist", "reorient", "confirm", "clarify",
    "relieve_load", "reinforce", "skipped", "free",
]
COMPOSE_KINDS: tuple[str, ...] = get_args(ComposeKind)

LOAD_ITEMS = ("c1", "c2", "c3", "c4", "c5", "c6")
REFLECTION_ITEMS = ("r1", "r2", "r3", "r4", "r5", "r6")


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MessageForm(Form):
    """Formulário cujos trechos precisam estar na mensagem do aluno."""

    source_message: ClassVar[str] = ""

    def cited(self) -> Iterable[str]:
        return ()

    @model_validator(mode="after")
    def _quotes_are_in_the_message(self):
        message = _normalize(self.source_message)
        for quote in self.cited():
            if quote and _normalize(quote) not in message:
                raise ValueError(f"Trecho que não está na mensagem do aluno: {quote!r}")
        return self


class Checklist(Form):
    pass


class ChecklistItem(Form):
    marked: bool
    quote: str

    @model_validator(mode="after")
    def _marked_needs_a_quote(self):
        if self.marked and not self.quote.strip():
            raise ValueError("Item marcado sem trecho da mensagem.")
        return self


class LoadChecklist(Checklist):
    c1: ChecklistItem
    c2: ChecklistItem
    c3: ChecklistItem
    c4: ChecklistItem
    c5: ChecklistItem
    c6: ChecklistItem


class ReflectionChecklist(Checklist):
    r1: ChecklistItem
    r2: ChecklistItem
    r3: ChecklistItem
    r4: ChecklistItem
    r5: ChecklistItem
    r6: ChecklistItem


def checklist_score(checklist: Checklist) -> float:
    items = [getattr(checklist, name) for name in type(checklist).model_fields]
    return sum(item.marked for item in items) / len(items)


class MisconceptionHit(Form):
    misconception_id: str
    description: str
    concept_ids: list[str]
    relation_ids: list[str]
    quote: str

    @model_validator(mode="after")
    def _a_hit_needs_its_evidence(self):
        if not self.quote.strip():
            raise ValueError("Equívoco sem trecho da mensagem.")
        if self.misconception_id == NEW_MISCONCEPTION:
            if not self.description.strip():
                raise ValueError("Equívoco novo sem descrição.")
            if not (self.concept_ids or self.relation_ids):
                raise ValueError("Equívoco novo sem conceito ou relação.")
        return self


class TrackerOutput(MessageForm):
    message_type: MessageType
    concept_ids: list[str] = []
    relation_ids: list[str] = []
    misconceptions: list[MisconceptionHit] = []
    load_signals: LoadChecklist
    reflection_signals: ReflectionChecklist

    def cited(self) -> Iterable[str]:
        for hit in self.misconceptions:
            yield hit.quote
        for checklist in (self.load_signals, self.reflection_signals):
            for name in type(checklist).model_fields:
                yield getattr(checklist, name).quote


class FulfilmentOutput(MessageForm):
    fulfilled: bool
    quote: str

    def cited(self) -> Iterable[str]:
        yield self.quote

    @model_validator(mode="after")
    def _fulfilled_needs_a_quote(self):
        if self.fulfilled and not self.quote.strip():
            raise ValueError("Cumprimento sem trecho da mensagem.")
        return self


class ReinforcementFulfilmentOutput(MessageForm):
    fulfilled_ids: list[str]
    quotes: BaseModel

    def cited(self) -> Iterable[str]:
        yield from self.quotes.model_dump().values()

    @model_validator(mode="after")
    def _fulfilled_ids_need_quotes(self):
        given = self.quotes.model_dump()
        if len(set(self.fulfilled_ids)) != len(self.fulfilled_ids):
            raise ValueError("Subobjetivo repetido em fulfilled_ids.")
        for objective_id in self.fulfilled_ids:
            if not given[objective_id].strip():
                raise ValueError(f"Subobjetivo {objective_id} cumprido sem trecho da mensagem.")
        return self

    def fulfilled_quotes(self) -> dict[str, str]:
        given = self.quotes.model_dump()
        return {objective_id: given[objective_id] for objective_id in self.fulfilled_ids}


class LacunaPhasesOutput(Form):
    phases: Annotated[list[KolbPhase], Field(min_length=1, max_length=len(KOLB_PHASES))]

    @model_validator(mode="after")
    def _distinct_and_starting_at_ec(self):
        if len(set(self.phases)) != len(self.phases):
            raise ValueError("Fase repetida.")
        if self.phases[0] != "EC":
            raise ValueError("A primeira fase da lacuna é sempre a EC.")
        return self


class FacilitatorChoiceOutput(Form):
    phase: KolbPhase


class ExampleClaim(Form):
    """Uma afirmação sobre o exemplo proposto, no formato de `check_test_case`."""

    property: str
    input: dict[str, str]


class StudentMessageOutput(Form):
    text: Annotated[str, Field(min_length=1)]


class FacilitatorOutput(Form):
    text: Annotated[str, Field(min_length=1)]
    kind: ComposeKind
    phase: KolbPhase
    test_case: list[ExampleClaim] | None = None


class AnswerJudgeOutput(Form):
    reveals_answer: bool
    evidence: str


def _closed(ids: Iterable[str], extra: Iterable[str] = ()):
    options = tuple(dict.fromkeys((*ids, *extra)))
    if not options:
        return Annotated[list[str], Field(max_length=0)]
    return list[Literal[options]]


def _bound(base: type[MessageForm], message: str, **fields) -> type:
    form = create_model(f"{base.__name__}ThisTurn", __base__=base, **fields)
    form.source_message = message
    return form


def tracker_form(
    message: str,
    *,
    concept_ids: Iterable[str],
    relation_ids: Iterable[str],
    active_misconception_ids: Iterable[str],
) -> type[TrackerOutput]:
    concepts, relations = _closed(concept_ids), _closed(relation_ids)
    hit = create_model(
        "MisconceptionHitThisTurn",
        __base__=MisconceptionHit,
        misconception_id=(Literal[tuple(dict.fromkeys((*active_misconception_ids, NEW_MISCONCEPTION)))], ...),
        concept_ids=(concepts, ...),
        relation_ids=(relations, ...),
    )
    return _bound(
        TrackerOutput,
        message,
        concept_ids=(concepts, ...),
        relation_ids=(relations, ...),
        misconceptions=(list[hit], ...),
    )


def fulfilment_form(message: str) -> type[FulfilmentOutput]:
    return _bound(FulfilmentOutput, message)


def reinforcement_fulfilment_form(
    message: str, *, open_objective_ids: Iterable[str]
) -> type[ReinforcementFulfilmentOutput]:
    open_ids = tuple(dict.fromkeys(open_objective_ids))
    quotes = create_model(
        "QuotesByObjective",
        __base__=Form,
        **{objective_id: (str, ...) for objective_id in open_ids},
    )
    return _bound(
        ReinforcementFulfilmentOutput,
        message,
        fulfilled_ids=(_closed(open_ids), ...),
        quotes=(quotes, ...),
    )


def facilitator_form(kind: ComposeKind, phase: KolbPhase) -> type[FacilitatorOutput]:
    return create_model(
        "FacilitatorOutputThisTurn",
        __base__=FacilitatorOutput,
        kind=(Literal[kind], ...),
        phase=(Literal[phase], ...),
    )
