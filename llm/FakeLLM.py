import json
from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel

from .LLMClient import CallPoint, LLMClient, LLMError


class FakeLLM(LLMClient):
    """Responde por ponto de chamada.

    Cada resposta é um `dict`, um modelo Pydantic ou o texto cru (para simular uma saída
    inválida). Uma resposta sozinha se repete; uma lista é consumida na ordem, uma por
    tentativa. A saída passa pela mesma validação do cliente real.
    """

    model = "fake"

    def __init__(self, responses: Mapping[CallPoint, object], *, log_path: Path, **options) -> None:
        super().__init__(log_path=log_path, **options)
        self._responses = {
            point: list(value) if isinstance(value, list) else value
            for point, value in responses.items()
        }

    def _complete(self, call_point: CallPoint, text: str, schema: dict, think: bool) -> str:
        response = self._responses.get(call_point)
        if isinstance(response, list):
            response = response.pop(0) if response else None
        if response is None:
            raise LLMError(f"FakeLLM sem resposta pronta para {call_point.value}.")

        if isinstance(response, BaseModel):
            return response.model_dump_json()
        if isinstance(response, str):
            return response
        return json.dumps(response, ensure_ascii=False)
