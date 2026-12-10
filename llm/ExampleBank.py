import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from cognitive_environment.ObjectiveTree import KOLB_PHASES, KolbPhase

from .Embedder import Embedder

EXAMPLES_PATH = Path(__file__).resolve().parent.parent / "data" / "exemplos" / "intervencoes.json"

KINDS = (
    "new_objective",
    "insist",
    "deepen",
    "reorient",
    "confirm",
    "clarify",
    "relieve_load",
    "reinforce",
    "skipped",
    "free",
)
"""Os valores de `kind` do pedido `compose` (`docs/arquitetura_camada_ia.md`)."""

BM25_K1 = 1.5
BM25_B = 0.75
RRF_K = 60
"""Constante da fusão por posição (reciprocal rank fusion) entre BM25 e busca densa."""


@dataclass(frozen=True)
class Example:
    phase: KolbPhase
    kind: str
    text: str


NEUTRAL_EXAMPLES_PATH = EXAMPLES_PATH.with_name("intervencoes_neutras.json")


def load_neutral_examples(path: Path = NEUTRAL_EXAMPLES_PATH) -> list[Example]:
    """Uma fala sem assunto por `kind`, valendo para todas as fases (assunto gerado pelo LLM)."""
    texts = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(texts) != set(KINDS):
        raise ValueError(f"As falas neutras precisam cobrir os kinds {KINDS}.")
    return [Example(phase, kind, text) for kind, text in texts.items() for phase in KOLB_PHASES]


def load_examples(path: Path = EXAMPLES_PATH) -> list[Example]:
    examples = [
        Example(item["phase"], item["kind"], item["text"])
        for item in json.loads(Path(path).read_text(encoding="utf-8"))
    ]
    for example in examples:
        if example.phase not in KOLB_PHASES:
            raise ValueError(f"Fase de Kolb desconhecida: {example.phase!r}")
        if example.kind not in KINDS:
            raise ValueError(f"kind desconhecido: {example.kind!r}")
    return examples


class ExampleBank:
    """Busca híbrida em memória (BM25 + densa) sobre os exemplos de intervenção.

    O índice é montado na criação, com o `embedder` recebido; a consulta usa o mesmo.
    """

    def __init__(self, examples: list[Example], embedder: Embedder) -> None:
        self.examples = list(examples)
        self.embedder = embedder
        self._tokens = [_tokenize(example.text) for example in self.examples]
        self._doc_freq = Counter(word for tokens in self._tokens for word in set(tokens))
        self._avg_length = sum(map(len, self._tokens)) / len(self._tokens) if self._tokens else 0.0
        self._vectors = embedder.embed([example.text for example in self.examples]) if examples else []

    def search(self, request: str, *, phase: KolbPhase, kind: str, k: int = 3) -> list[Example]:
        """Os `k` exemplos da fase e do `kind` mais parecidos com o pedido."""
        candidates = [
            i for i, example in enumerate(self.examples)
            if example.phase == phase and example.kind == kind
        ]
        if not candidates or k <= 0:
            return []

        query_tokens = _tokenize(request)
        query_vector = self.embedder.embed([request])[0]
        by_bm25 = sorted(candidates, key=lambda i: -self._bm25(query_tokens, i))
        by_dense = sorted(candidates, key=lambda i: -_cosine(query_vector, self._vectors[i]))

        score = {i: 0.0 for i in candidates}
        for ranking in (by_bm25, by_dense):
            for rank, i in enumerate(ranking):
                score[i] += 1 / (RRF_K + rank + 1)
        best = sorted(candidates, key=lambda i: (-score[i], i))[:k]
        return [self.examples[i] for i in best]

    def _bm25(self, query_tokens: list[str], index: int) -> float:
        tokens = self._tokens[index]
        counts = Counter(tokens)
        total = len(self._tokens)
        score = 0.0
        for word in set(query_tokens):
            frequency = counts[word]
            if not frequency:
                continue
            docs = self._doc_freq[word]
            idf = math.log(1 + (total - docs + 0.5) / (docs + 0.5))
            norm = 1 - BM25_B + BM25_B * len(tokens) / (self._avg_length or 1.0)
            score += idf * frequency * (BM25_K1 + 1) / (frequency + BM25_K1 * norm)
        return score


def _tokenize(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(char for char in plain if not unicodedata.combining(char))
    return re.findall(r"\w+", plain)


def _cosine(a: list[float], b: list[float]) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0
