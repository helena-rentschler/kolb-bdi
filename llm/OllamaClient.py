import http.client
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from .call_log import DEFAULT_LOG_PATH
from .config import LLM_MODEL, LLM_THINK, OLLAMA_KEEP_ALIVE, OLLAMA_TIMEOUT_SECONDS, OLLAMA_URL
from .LLMClient import CallPoint, LLMClient, LLMError


class OllamaClient(LLMClient):
    def __init__(
        self,
        *,
        model: str = LLM_MODEL,
        url: str = OLLAMA_URL,
        timeout: float = OLLAMA_TIMEOUT_SECONDS,
        log_path: Path = DEFAULT_LOG_PATH,
        always_think: bool = LLM_THINK,
        **options,
    ) -> None:
        super().__init__(log_path=log_path, **options)
        self.model = model
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.always_think = always_think
        # Cada agente chama o LLM na sua thread: o raciocínio da última resposta é da thread.
        self._last = threading.local()

    def _thinking(self) -> str | None:
        return getattr(self._last, "thinking", None)

    def _complete(self, call_point: CallPoint, text: str, schema: dict, think: bool) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": text}],
            "format": schema,
            "think": think or self.always_think,
            "stream": False,
            # O Ollama descarrega o modelo após 5 min parado e a recarga custa ~60 s num turno do aluno.
            "keep_alive": OLLAMA_KEEP_ALIVE,
        }
        request = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                message = json.load(response)["message"]
                self._last.thinking = message.get("thinking") or None
                return message["content"]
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
