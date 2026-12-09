"""Pares de pergunta ruim → boa, com o motivo, dados ao Facilitator como exemplo no prompt.

Por ora o banco tem assuntos fixos (frações, conjuntos numéricos, evaporação) mais um grupo
"geral", sem assunto. O assunto do pedido é achado por palavras-chave; sem busca densa.
"""

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from cognitive_environment.ObjectiveTree import KOLB_PHASES, KolbPhase

PAIRS_PATH = Path(__file__).resolve().parent.parent / "data" / "exemplos" / "perguntas.json"
GENERAL = "geral"

SUBJECT_KEYWORDS = {
    "fracoes": r"fra[cç]|numerador|denominador",
    "conjuntos_numericos": r"conjunto|natura|inteiro|racion|irracion|reta numerica",
    "evaporacao": r"evapora|vapor|varal|secar|seca",
}
"""A ordem importa: o primeiro assunto que casar com o texto vence."""


@dataclass(frozen=True)
class QuestionPair:
    subject: str
    phase: KolbPhase
    bad: str
    good: str
    why: str


def load_pairs(path: Path = PAIRS_PATH) -> list[QuestionPair]:
    pairs = [
        QuestionPair(item["assunto"], item["fase"], item["ruim"], item["boa"], item["porque"])
        for item in json.loads(Path(path).read_text(encoding="utf-8"))
    ]
    for pair in pairs:
        if pair.phase not in KOLB_PHASES:
            raise ValueError(f"Fase de Kolb desconhecida: {pair.phase!r}")
        if pair.subject != GENERAL and pair.subject not in SUBJECT_KEYWORDS:
            raise ValueError(f"Assunto desconhecido: {pair.subject!r}")
    return pairs


def detect_subject(text: str) -> str:
    plain = _plain(text)
    for subject, pattern in SUBJECT_KEYWORDS.items():
        if re.search(pattern, plain):
            return subject
    return GENERAL


def pairs_for(pairs: list[QuestionPair], *, phase: KolbPhase, text: str, k: int = 3) -> list[QuestionPair]:
    """Os pares da fase: primeiro os do assunto do texto, depois os gerais, até `k`."""
    subject = detect_subject(text)
    same_phase = [pair for pair in pairs if pair.phase == phase]
    of_subject = [pair for pair in same_phase if pair.subject == subject and subject != GENERAL]
    general = [pair for pair in same_phase if pair.subject == GENERAL]
    return (of_subject + general)[:k]


def format_pairs(pairs: list[QuestionPair]) -> str:
    return "\n".join(f'- Ruim: "{p.bad}" ({p.why})\n  Boa: "{p.good}"' for p in pairs) or "- nenhum"


def _plain(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in plain if not unicodedata.combining(char))
