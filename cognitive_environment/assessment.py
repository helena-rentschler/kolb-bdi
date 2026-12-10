"""Relevância para o objetivo, Lacuna e carga cognitiva: números calculados pelo código, sem LLM."""
import re
import unicodedata
from collections.abc import Iterable

from .KnowledgeGraph import Concept, Relation
from .constants import (
    CONFIDENCE_MIN,
    INSISTANCE_THRESHOLD,
    DOUBT_LOAD,
    LOAD_ALPHA,
    OFFTOPIC_N,
    RELEVANCE_CONFIDENCE_FLOOR,
    RELEVANCE_LIMIAR,
    SHORTENING_RATIO,
)

Target = Concept | Relation


def weight(target: Target) -> float:
    """Conceitos importantes e pouco dominados pesam mais; domínio incerto pesa menos.

    peso = importance × (1 − mastery) × (floor + (1 − floor) × confidence)
    """
    floor = RELEVANCE_CONFIDENCE_FLOOR
    return (
        target.importance
        * (1 - target.mastery)
        * (floor + (1 - floor) * target.confidence)
    )


def relevance_to_objective(
    targets: Iterable[Target],
    objective_targets: Iterable[Target],
) -> float:
    """Quanto os alvos de uma Evidência (ou Equívoco) coincidem com os do Objetivo atual.

    relevância = Σ pesos dos alvos em comum com o objetivo ÷ Σ pesos dos alvos.
    Sem alvos (ou com peso total 0), a relevância é 0.
    """
    unique = {id(t): t for t in targets}
    total = sum(weight(t) for t in unique.values())
    if total == 0:
        return 0.0
    in_objective = {id(t) for t in objective_targets}
    shared = sum(weight(t) for key, t in unique.items() if key in in_objective)
    return shared / total


def is_off_topic(relevance: float) -> bool:
    """Fora do assunto: relevância abaixo do limiar."""
    return relevance < RELEVANCE_LIMIAR


_FILLER_WORDS = frozenset(
    "que qual quais quem como onde quando porque por para com sem uma uns umas dos das nos nas "
    "pelo pela isso isto esse essa este esta aquilo nao sim mais menos muito pouco ser sao era "
    "foi tem ter vai voce eu ele ela gente acho sei qualquer melhor".split()
)
_STEM = 5
"""Letras comparadas por palavra: "fração" e "frações", "dividir" e "dividiu" contam como a mesma."""


def _content_words(text: str) -> set[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in folded if not unicodedata.combining(char))
    return {
        word[:_STEM]
        for word in re.findall(r"\w+", plain)
        if word not in _FILLER_WORDS and (len(word) >= 3 or any(c.isdigit() for c in word))
    }


def quote_touches_objective(quote: str, objective_text: str) -> bool:
    """O trecho citado pelo juiz divide alguma palavra de conteúdo (ou número) com o objetivo.

    O juiz (L4) às vezes cita a mensagem inteira mesmo fora do assunto ("qual o melhor time de
    futebol?"); só um trecho que toca o objetivo mantém a resposta no assunto."""
    return bool(_content_words(quote) & _content_words(objective_text))


def lacuna(targets: Iterable[Target]) -> tuple[Target, ...]:
    """Os alvos de menor Domínio entre os que têm Confiança suficiente.

    Vazia quando nenhum alvo tem confiança ≥ CONFIDENCE_MIN: aí o tutor faz
    uma pergunta de confirmação em vez de decompor. Empates no menor domínio
    entram todos.
    """
    unique = {id(t): t for t in targets}
    confident = [t for t in unique.values() if t.confidence >= CONFIDENCE_MIN]
    if not confident:
        return ()
    lowest = min(t.mastery for t in confident)
    return tuple(t for t in confident if abs(t.mastery - lowest) < 1e-9)


def behavior_load(
    *,
    insistance: int,
    offtopic: int,
    help_requests: int,
    window: int,
    length: int,
    previous_lengths: Iterable[int],
    misconception_reappeared: bool,
) -> float:
    """Carga cognitiva vista no comportamento: a média de cinco sinais entre 0 e 1.

    Insistência e fora do assunto contam em relação aos limites que disparam a decomposição;
    pedidos de ajuda, em relação à janela de mensagens; o tamanho e o equívoco que reaparece
    valem 0 ou 1.
    """
    previous = list(previous_lengths)
    shortening = bool(previous) and length <= SHORTENING_RATIO * sum(previous) / len(previous)
    signals = (
        min(insistance / INSISTANCE_THRESHOLD, 1.0),
        min(offtopic / OFFTOPIC_N, 1.0),
        min(help_requests / window, 1.0),
        float(shortening),
        float(misconception_reappeared),
    )
    return sum(signals) / len(signals)


def cognitive_load(text_load: float, behavior: float, *, doubt: bool = False) -> float:
    """Carga final: α × texto + (1 − α) × comportamento. Uma dúvida clara leva a carga a pelo
    menos DOUBT_LOAD: sozinha ela marca um item de seis e não passaria do limiar."""
    load = LOAD_ALPHA * text_load + (1 - LOAD_ALPHA) * behavior
    return max(load, DOUBT_LOAD) if doubt else load


def most_relevant_misconception(candidates, objective_targets: Iterable[Target]):
    """O equívoco mais relevante para o Objetivo atual, ou None se nenhum passa do limiar."""
    objective_targets = tuple(objective_targets)
    scored = [
        (relevance_to_objective((*m.target_concepts, *m.target_relations), objective_targets), m)
        for m in candidates
    ]
    relevant = [(score, m) for score, m in scored if not is_off_topic(score)]
    return max(relevant, key=lambda pair: pair[0])[1] if relevant else None
