import hashlib
import http.client
import json
import math
import re
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from collections.abc import Sequence

from .config import EMBEDDING_MODEL, OLLAMA_TIMEOUT_SECONDS, OLLAMA_URL
from .LLMClient import LLMError


class Embedder(ABC):
    """Transforma textos em vetores. O índice e a consulta precisam usar o mesmo `model`."""

    model: str

    @abstractmethod
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Um vetor por texto, na mesma ordem, ou levanta `LLMError`."""


class OllamaEmbedder(Embedder):
    def __init__(
        self,
        *,
        model: str = EMBEDDING_MODEL,
        url: str = OLLAMA_URL,
        timeout: float = OLLAMA_TIMEOUT_SECONDS,
    ) -> None:
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        body = {"model": self.model, "input": list(texts)}
        request = urllib.request.Request(
            f"{self.url}/api/embed",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                vectors = json.load(response)["embeddings"]
            if len(vectors) != len(texts):
                raise ValueError(f"{len(vectors)} vetores para {len(texts)} textos")
            return [[float(x) for x in vector] for vector in vectors]
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as failure:
            raise LLMError(
                f"Falha nos embeddings do Ollama em {self.url}: {failure!r}{_error_body(failure)}"
            ) from failure


def _error_body(failure: Exception) -> str:
    if not isinstance(failure, urllib.error.HTTPError):
        return ""
    try:
        return f" {failure.read().decode(errors='replace')}"
    except (OSError, http.client.HTTPException):
        return ""


class FakeEmbedder(Embedder):
    """Embedding determinístico para testes: palavras viram posições de um vetor normalizado."""

    model = "fake-embedding"

    def __init__(self, dimensions: int = 64) -> None:
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"\w+", text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            vector[int.from_bytes(digest[:4], "big") % self.dimensions] += 1.0
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]
