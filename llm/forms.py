"""Formulários de saída dos pontos L3 a L8, com os ids fechados a cada turno.

Os formulários com ids vêm de uma função `*_form`, que monta um modelo novo a partir do
estado do ambiente: o JSON Schema ganha os ids como `enum` e o código recusa qualquer
trecho (`quote`) que não esteja na mensagem do aluno. Uma saída recusada entra na
nova tentativa do `LLMClient.ask`. Todos os campos são obrigatórios.
"""

import re
import unicodedata
from collections.abc import Iterable
from typing import Annotated, ClassVar, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, create_model, model_validator

from cognitive_environment.Message import MessageType
from cognitive_environment.ObjectiveTree import KOLB_PHASES, KolbPhase

NEW_MISCONCEPTION = "new"

ComposeKind = Literal[
    "new_objective", "insist", "deepen", "reorient", "confirm", "clarify",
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

    @model_validator(mode="before")
    @classmethod
    def _drop_what_the_message_does_not_show(cls, data):
        """Equívoco ou sinal citado de fora da mensagem (ex.: da mensagem anterior) fica sem evidência
        e sai da saída; antes, a saída inteira era recusada e o tutor ficava sem responder."""
        if not isinstance(data, dict):
            return data
        message = _normalize(cls.source_message)

        def shown(quote) -> bool:
            return not isinstance(quote, str) or _normalize(quote) in message

        data = dict(data)
        if isinstance(data.get("misconceptions"), list):
            data["misconceptions"] = [
                hit for hit in data["misconceptions"] if not isinstance(hit, dict) or shown(hit.get("quote"))
            ]
        for name in ("load_signals", "reflection_signals"):
            if isinstance(data.get(name), dict):
                data[name] = {
                    key: ({"marked": False, "quote": ""} if isinstance(item, dict) and not shown(item.get("quote")) else item)
                    for key, item in data[name].items()
                }
        return data

    def cited(self) -> Iterable[str]:
        for hit in self.misconceptions:
            yield hit.quote
        for checklist in (self.load_signals, self.reflection_signals):
            for name in type(checklist).model_fields:
                yield getattr(checklist, name).quote


class FulfilmentOutput(MessageForm):
    fulfilled: bool
    quote: str
    missing: str
    """Resposta certa mas incompleta: o que ainda falta o aluno mostrar. Vazio nos outros casos."""

    def cited(self) -> Iterable[str]:
        yield self.quote

    @model_validator(mode="after")
    def _fulfilled_needs_a_quote(self):
        if self.fulfilled and not self.quote.strip():
            raise ValueError("Cumprimento sem trecho da mensagem.")
        if self.fulfilled and self.missing.strip():
            raise ValueError("Objetivo cumprido não pode ter algo faltando (missing).")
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


MAX_SPEECH_SENTENCES = 3
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_BREAK.split(text.strip()) if part]


def closed(sentence: str) -> str:
    """Frase sem pontuação final ganha um ponto: sem ele, juntar as partes colava duas frases."""
    sentence = sentence.strip()
    return sentence if not sentence or sentence[-1] in ".!?:;…" else sentence + "."


def _is_question(sentence: str) -> bool:
    return "?" in sentence


_YES_NO_QUESTION = re.compile(
    r"^(?:[^,?]{1,40},\s*)?(?:(voce )?(ja|consegue|sabe|conhece|costuma)\b|(sera que|da para)\b)"
)
"""Pergunta que o aluno responde com sim ou não, sem mostrar o raciocínio."""


def is_yes_no_question(sentence: str) -> bool:
    folded = unicodedata.normalize("NFKD", sentence.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return bool(_YES_NO_QUESTION.search(plain.lstrip("¿ ")))


_YES_NO_LEAD = re.compile(
    r"^(?P<lead>[^,?]{1,40},\s*)?\s*(?:você\s+|voce\s+)?(?:já\s+|ja\s+)?(?:consegue|sabe|saberia|conseguiria|pode)\s+"
    r"(?:imaginar|dizer|explicar|pensar|perceber|descobrir|ver|contar)\s+"
    r"(?=(?:como|por\s*que|porque|o\s+que|qual|quais|quanto|quantos|quantas|onde|quando|de\s+onde|para\s+onde|pra\s+onde)\b)",
    re.IGNORECASE,
)
"""Começo de sim ou não diante de uma pergunta que, na verdade, pede o como ou o porquê."""


def open_up(question: str) -> str:
    """"Você consegue imaginar como X?" vira "Como X?": a pergunta já pedia o raciocínio."""
    match = _YES_NO_LEAD.match(question)
    if not match:
        return question
    rest = question[match.end():]
    # Com um começo ("Com o desenho, você consegue ver qual…?"), ele fica e a pergunta segue minúscula.
    lead = match.group("lead")
    return lead + rest if lead else rest[:1].upper() + rest[1:]


class SpeechParts(Form):
    """L8: a fala em partes, que o código junta. A forma (frases e pergunta final) vem do formulário."""

    reconhecimento: str
    """O que o aluno disse, reconhecido numa frase; vazio quando não há o que reconhecer."""
    situacao: str
    """A situação ou o passo proposto, sem pergunta."""
    pergunta: Annotated[str, Field(min_length=1)]
    """Uma única pergunta aberta, no fim."""
    kind: ComposeKind
    phase: KolbPhase
    test_case: list[ExampleClaim] | None

    @model_validator(mode="before")
    @classmethod
    def _repair_shape(cls, data):
        """Conserta a forma em vez de recusar: fica só a última pergunta, no fim, e no máximo 3 frases.

        Com o qwen3, recusar fazia a fala inteira (quase sempre boa) virar a reserva genérica.
        Sem nenhuma pergunta, a fala segue como veio e a validação abaixo a recusa.
        """
        if not isinstance(data, dict) or not all(
            isinstance(data.get(k), str) for k in ("reconhecimento", "situacao", "pergunta")
        ):
            return data
        recognition, situation, question = (
            split_sentences(data[k]) for k in ("reconhecimento", "situacao", "pergunta")
        )
        asks = [s for s in question if _is_question(s)] or [s for s in recognition + situation if _is_question(s)]
        if not asks:
            return data
        asks = [open_up(s) for s in asks]
        # Fica a última pergunta aberta; uma de sim ou não ("Você consegue explicar?") só se não houver outra.
        asks = [s for s in asks if not is_yes_no_question(s)] or asks
        kept_recognition = [s for s in recognition if not _is_question(s)][:1]
        statements = [s for s in situation + question if not _is_question(s)]
        hint = [s for s in split_sentences(data.get("pista") or "") if not _is_question(s)][:1]
        if data.get("kind") == "relieve_load":
            # Na pista o fato manda: sem espaço, sai o reconhecimento, não a pista nem a cena.
            statements = statements[: MAX_SPEECH_SENTENCES - 1 - len(hint)]
            kept_recognition = kept_recognition[: MAX_SPEECH_SENTENCES - 1 - len(hint) - len(statements)]
        statements = statements[: MAX_SPEECH_SENTENCES - 1 - len(kept_recognition)]
        repaired = data | {
            "reconhecimento": " ".join(map(closed, kept_recognition)),
            "situacao": " ".join(map(closed, statements)),
            "pergunta": asks[-1],
        }
        if "pista" in data:
            repaired["pista"] = " ".join(map(closed, hint))
        return repaired

    @model_validator(mode="after")
    def _one_final_question(self):
        for name in ("reconhecimento", "situacao"):
            if "?" in getattr(self, name):
                raise ValueError(f"`{name}` não pode ter pergunta: a única pergunta vai em `pergunta`.")
        question = self.pergunta.strip()
        if question.count("?") != 1 or not question.endswith("?") or len(split_sentences(question)) != 1:
            raise ValueError("`pergunta` precisa ser uma única frase, terminada em '?'.")
        sentences = sum(len(split_sentences(part)) for part in self.parts())
        if sentences > MAX_SPEECH_SENTENCES:
            raise ValueError(
                f"A fala inteira tem {sentences} frases; o máximo é {MAX_SPEECH_SENTENCES}, contando as três partes."
            )
        return self

    def parts(self) -> list[str]:
        pieces = (self.reconhecimento, self.situacao, getattr(self, "pista", ""), self.pergunta)
        return [part.strip() for part in pieces if part.strip()]

    def to_output(self) -> FacilitatorOutput:
        return FacilitatorOutput(
            text=" ".join(self.parts()), kind=self.kind, phase=self.phase, test_case=self.test_case
        )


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


class HintParts(SpeechParts):
    """L8 do `relieve_load`: a pista tem campo próprio. Como regra no prompt, o qwen3 só
    descrevia a cena e perguntava de novo; um campo obrigatório ele preenche."""

    pista: str
    """O fato novo, afirmado numa frase, que o aluno usa para responder; sem pergunta."""


def facilitator_form(kind: ComposeKind, phase: KolbPhase) -> type[SpeechParts]:
    return create_model(
        "SpeechPartsThisTurn",
        __base__=HintParts if kind == "relieve_load" else SpeechParts,
        kind=(Literal[kind], ...),
        phase=(Literal[phase], ...),
    )


class ConceptSpec(Form):
    id: Annotated[str, Field(pattern=r"^c[0-9]+$")]
    label: Annotated[str, Field(min_length=1)]
    importance: Annotated[float, Field(ge=0, le=1)]


class RelationSpec(Form):
    id: Annotated[str, Field(pattern=r"^r[0-9]+$")]
    type: Annotated[str, Field(min_length=1)]
    concept_a_id: str
    concept_b_id: str
    importance: Annotated[float, Field(ge=0, le=1)]


class KnowledgeGraphOutput(Form):
    """L1: o grafo do assunto a partir da intenção de aprendizagem."""

    concepts: Annotated[list[ConceptSpec], Field(min_length=3, max_length=10)]
    relations: Annotated[list[RelationSpec], Field(min_length=2, max_length=14)]

    @model_validator(mode="after")
    def _ids_are_consistent(self):
        concept_ids = [c.id for c in self.concepts]
        if len(set(concept_ids)) != len(concept_ids):
            raise ValueError("Id de conceito repetido.")
        relation_ids = [r.id for r in self.relations]
        if len(set(relation_ids)) != len(relation_ids):
            raise ValueError("Id de relação repetido.")
        for relation in self.relations:
            for end in (relation.concept_a_id, relation.concept_b_id):
                if end not in concept_ids:
                    raise ValueError(f"Relação {relation.id} liga um conceito que não existe: {end}.")
        return self


class ObjectiveTreeOutput(Form):
    """L2: a árvore de objetivos sobre o grafo. Os filhos seguem as fases EC, OR, CA, EA."""

    main_objective: Annotated[str, Field(min_length=1)]
    objectives: list

    @model_validator(mode="before")
    @classmethod
    def _put_phases_in_order(cls, data):
        # Fora de ordem não é erro do conteúdo: o código ordena os filhos pela fase e põe
        # o primeiro objetivo EC no começo. Com fase faltando ou repetida (OR, CA, EA, EA), as fases
        # dos 4 filhos vêm da posição, na ordem em que o modelo os escreveu.
        if not isinstance(data, dict) or not isinstance(data.get("objectives"), list):
            return data
        order = {phase: index for index, phase in enumerate(KOLB_PHASES)}

        def rank(item):
            return order.get(item.get("kolb_phase"), len(order)) if isinstance(item, dict) else len(order)

        objectives = []
        for parent in data["objectives"]:
            if isinstance(parent, dict) and isinstance(parent.get("children"), list):
                kids = parent["children"]
                phases = [k.get("kolb_phase") if isinstance(k, dict) else None for k in kids]
                if sorted(phases, key=lambda p: order.get(p, len(order))) == list(KOLB_PHASES):
                    kids = sorted(kids, key=rank)
                elif len(kids) == len(KOLB_PHASES) and all(isinstance(k, dict) for k in kids):
                    kids = [{**k, "kolb_phase": phase} for k, phase in zip(kids, KOLB_PHASES)]
                parent = {**parent, "children": kids}
            objectives.append(parent)
        first_ec = next((o for o in objectives if isinstance(o, dict) and o.get("kolb_phase") == "EC"), None)
        if first_ec is not None:
            objectives.remove(first_ec)
            objectives.insert(0, first_ec)
        return {**data, "objectives": objectives}

    @model_validator(mode="after")
    def _starts_with_an_experience(self):
        # A sessão começa pelo ramo EC: sem ele, não há primeiro objetivo.
        if self.objectives and self.objectives[0].kolb_phase != "EC":
            raise ValueError(
                "O primeiro objetivo do primeiro nível precisa ter kolb_phase EC (o mais concreto); "
                f"veio {self.objectives[0].kolb_phase}."
            )
        return self

    @model_validator(mode="after")
    def _starts_on_its_own(self):
        # A sessão começa pelo primeiro filho: ele não pode depender de algo feito antes.
        first = self.objectives[0].children[0] if self.objectives and self.objectives[0].children else None
        if first is not None and _DEPENDS_ON_BEFORE.search(first.description):
            raise ValueError(
                f"O primeiro objetivo da sessão, {first.description!r}, depende de algo feito antes: "
                "ele abre a trilha e precisa apresentar a situação pela primeira vez."
            )
        return self

    @model_validator(mode="after")
    def _phases_in_order(self):
        for parent in self.objectives:
            phases = [child.kolb_phase for child in parent.children]
            if phases != list(KOLB_PHASES):
                raise ValueError(
                    f"Os filhos de {parent.description!r} precisam seguir EC, OR, CA, EA; vieram {phases}."
                )
        return self


_NEEDS_A_CLASSROOM = re.compile(
    r"\b(turmas?|sala de aula|colegas?|professora?s?|professores|alunos|(?:d|n)a sala\b(?! de (?:estar|jantar|espera)))\b",
    re.IGNORECASE,
)
"""O aluno conversa sozinho com o assistente: a situação não pode depender de uma sala de aula."""
_DEPENDS_ON_BEFORE = re.compile(
    r"^\s*(repetir|refazer|retomar|continuar)\b|\b(de novo|novamente|o mesmo processo|o processo anterior|as? mesmas? regras?|o mesmo (?:jeito|método|metodo|raciocínio|raciocinio))\b",
    re.IGNORECASE,
)
_ASKS_TO_CHOOSE = re.compile(r"\bdizer (se|qual|quais)\b", re.IGNORECASE)
_STARTS_WITH_A_VERB = re.compile(r"^\s*\w{3,}(ar|er|ir)\b", re.IGNORECASE)
TITLE_MAX_WORDS = 8
"""O prompt pede até 6 palavras; o formulário tolera um pouco mais."""
_PHASE_SUFFIX = re.compile(r"\s*\((?:EC|OR|CA|EA)\)\s*$")


class ObjectiveSpec(Form):
    @model_validator(mode="after")
    def _has_targets(self):
        if not self.target_concepts and not self.target_relations:
            raise ValueError(f"O objetivo {self.description!r} não tem conceito nem relação.")
        return self

    @model_validator(mode="after")
    def _without_the_phase_in_the_text(self):
        # O modelo às vezes repete a fase no fim da descrição, como "... o total (EC)".
        self.description = _PHASE_SUFFIX.sub("", self.description)
        return self

    @model_validator(mode="after")
    def _does_not_ask_to_choose(self):
        # "Dizer se é própria ou imprópria" vira pergunta de sim ou não; o juiz reprova e sai a
        # fala reserva (sessão 2026-12-08_185149).
        found = _ASKS_TO_CHOOSE.search(self.description)
        if found:
            raise ValueError(
                f"O objetivo {self.description!r} pede {found.group(0)!r}, uma escolha entre opções: "
                "peça o raciocínio, com explicar como ou explicar por quê."
            )
        return self

    @model_validator(mode="after")
    def _can_be_done_alone(self):
        found = _NEEDS_A_CLASSROOM.search(self.description)
        if found:
            raise ValueError(
                f"O objetivo {self.description!r} depende de {found.group(0)!r}: "
                "o aluno está sozinho, use uma situação que ele faça onde estiver."
            )
        return self


_ONLY_TELLS = re.compile(r"^\s*(descrever|dizer|explicar|formular|justificar|definir|observar o que)\b", re.IGNORECASE)
"""Começo de um objetivo que só pede contar o que se viu, sem nada para fazer antes."""


class ObjectiveLeafSpec(ObjectiveSpec):
    @model_validator(mode="after")
    def _ec_has_something_to_do(self):
        # A sessão começa pelo filho EC: se ele só pede descrever, o aluno nunca vive a experiência
        # (sessões 2026-12-08_183723 a _184244, em que a experiência ficou no objetivo de cima).
        if self.kolb_phase == "EC" and _ONLY_TELLS.search(self.description):
            raise ValueError(
                f"O filho EC {self.description!r} só pede descrever ou explicar: ele é por onde o aluno "
                "começa, então precisa trazer a experiência inteira, com uma ação (separar, dividir, "
                "estender, contar...) e os dados."
            )
        return self


class ObjectiveTopSpec(ObjectiveSpec):
    @model_validator(mode="after")
    def _is_a_title(self):
        # O aluno não faz o objetivo de cima; com uma experiência nele, o filho OR retomava
        # algo que o aluno nunca viu (sessões 2026-12-08_184833 a _185424).
        if len(self.description.split()) > TITLE_MAX_WORDS or _STARTS_WITH_A_VERB.search(self.description):
            raise ValueError(
                f"O objetivo de cima {self.description!r} precisa ser só o nome do ramo: até 6 palavras, "
                "sem verbo (por exemplo, \"Números que servem para contar\"). A experiência vai no filho EC."
            )
        return self


def objective_tree_form(
    *, concept_ids: Iterable[str], relation_ids: Iterable[str]
) -> type[ObjectiveTreeOutput]:
    """Os alvos de cada objetivo só podem ser ids do grafo já montado."""
    concepts, relations = _closed(concept_ids), _closed(relation_ids)

    def objective(name: str, base: type[ObjectiveSpec] = ObjectiveSpec, **extra):
        return create_model(
            name,
            __base__=base,
            description=(Annotated[str, Field(min_length=1)], ...),
            kolb_phase=(KolbPhase, ...),
            target_concepts=(concepts, ...),
            target_relations=(relations, ...),
            **extra,
        )

    leaf = objective("ObjectiveLeaf", ObjectiveLeafSpec)
    top = objective(
        "ObjectiveTop", ObjectiveTopSpec, children=(Annotated[list[leaf], Field(min_length=4, max_length=4)], ...)
    )
    return create_model(
        "ObjectiveTreeOutputThisGraph",
        __base__=ObjectiveTreeOutput,
        objectives=(Annotated[list[top], Field(min_length=2, max_length=3)], ...),
    )
