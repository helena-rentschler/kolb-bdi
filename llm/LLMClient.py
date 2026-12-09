import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from .call_log import append_call
from .config import LLM_MAX_ATTEMPTS
from .prompts import PROMPTS_DIR, load_prompt

Form = TypeVar("Form", bound=BaseModel)


class CallPoint(str, Enum):
    """Os oito pontos de chamada de `docs/arquitetura_camada_ia.md` e o do aluno simulado (SIM)."""

    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"
    L5 = "L5"
    L6 = "L6"
    L7 = "L7"
    L8 = "L8"
    L8J = "L8J"
    """O juiz curto das salvaguardas da fala (L8): confere se ela entrega a resposta."""
    SIM = "SIM"
    """Fala do aluno simulado: só existe na avaliação ponta a ponta, fora do tutor."""


RETRY_NOTE = "Sua resposta anterior foi recusada. Corrija e responda de novo: "


def _reasons(failure: Exception) -> str:
    if isinstance(failure, ValidationError):
        return "; ".join(error["msg"] for error in failure.errors())
    return str(failure)


class LLMError(Exception):
    """O LLM não devolveu uma resposta utilizável. O plano que chamou decide o que fazer."""


class LLMClient(ABC):
    """Pede ao modelo um formulário preenchido. Cada servidor implementa `_complete`."""

    model: str

    def __init__(
        self,
        *,
        log_path: Path,
        prompts_dir: Path = PROMPTS_DIR,
        max_attempts: int = LLM_MAX_ATTEMPTS,
    ) -> None:
        self.log_path = Path(log_path)
        self.prompts_dir = Path(prompts_dir)
        self.max_attempts = max_attempts

    def ask(
        self,
        call_point: CallPoint,
        form: type[Form],
        *,
        message_id: int,
        prompt_name: str,
        version: int,
        variables: Mapping[str, object],
        think: bool = False,
    ) -> Form:
        prompt = load_prompt(prompt_name, version, self.prompts_dir)
        text = prompt.render(variables)
        schema = form.model_json_schema()
        record = {
            "message_id": message_id,
            "call_point": call_point.value,
            "prompt_version": prompt.id,
            "model": self.model,
            "input": text,
        }
        started = time.perf_counter()

        def log(output: str | None, attempts: int, **extra: str) -> None:
            latency_ms = round((time.perf_counter() - started) * 1000)
            thinking = self._thinking()
            append_call(
                self.log_path,
                record
                | {"output": output, "latency_ms": latency_ms, "attempts": attempts}
                | ({"thinking": thinking} if thinking else {})
                | extra,
            )

        attempt_text = text
        for attempt in range(1, self.max_attempts + 1):
            output = None
            try:
                output = self._complete(call_point, attempt_text, schema, think)
                answer = form.model_validate_json(output)
            except (LLMError, ValidationError) as failure:
                error = failure
                attempt_text = f"{text}\n\n{RETRY_NOTE}{_reasons(failure)}"
            else:
                log(output, attempt)
                return answer

        log(output, self.max_attempts, error=str(error))
        raise LLMError(
            f"{call_point.value}: sem resposta válida em {self.max_attempts} tentativas: {error}"
        ) from error

    def _thinking(self) -> str | None:
        """O raciocínio do modelo na última tentativa desta thread, se o cliente o tiver."""
        return None

    @abstractmethod
    def _complete(self, call_point: CallPoint, text: str, schema: dict, think: bool) -> str:
        """Uma tentativa: devolve o texto do modelo ou levanta `LLMError`."""
