import http.client
import json
import urllib.error
import urllib.request
from pathlib import Path

from .call_log import DEFAULT_LOG_PATH
from .config import LLM_MODEL, OLLAMA_TIMEOUT_SECONDS, OLLAMA_URL
from .LLMClient import CallPoint, LLMClient, LLMError


class OllamaClient(LLMClient):
    def __init__(
        self,
        *,
        model: str = LLM_MODEL,
        url: str = OLLAMA_URL,
        timeout: float = OLLAMA_TIMEOUT_SECONDS,
        log_path: Path = DEFAULT_LOG_PATH,
        **options,
    ) -> None:
        super().__init__(log_path=log_path, **options)
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout

    def _complete(self, call_point: CallPoint, text: str, schema: dict, think: bool) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": text}],
            "format": schema,
            "think": think,
            "stream": False,
        }
        request = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)["message"]["content"]
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as failure:
            raise LLMError(
                f"Falha na chamada ao Ollama em {self.url}: {failure!r}{_error_body(failure)}"
            ) from failure


def _error_body(failure: Exception) -> str:
    """O motivo que o Ollama manda no corpo de um erro HTTP (ex.: modelo não baixado)."""
    if not isinstance(failure, urllib.error.HTTPError):
        return ""
    try:
        return f" {failure.read().decode(errors='replace')}"
    except (OSError, http.client.HTTPException):
        return ""
