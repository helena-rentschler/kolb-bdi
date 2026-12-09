"""Cliente Groq. Só para testes — o tutor de produção usa o OllamaClient."""
import copy
import os
from openai import OpenAI
from .LLMClient import LLMClient, CallPoint, LLMError


def sanitize_for_groq(schema: dict) -> dict:
    """Groq exige additionalProperties:false em todo objeto.
    
    O dict[str, str] (test_case.input) não é aceito — o campo test_case é
    removido do schema. O Facilitator não propõe exemplo no Groq, mas a
    fala ainda é gerada.
    """
    schema = copy.deepcopy(schema)
    schema.get("properties", {}).pop("test_case", None)
    schema.pop("required", None)
    schema["required"] = [
        k for k in schema.get("properties", {}) if k != "test_case"
    ]

    def _fix(node):
        if not isinstance(node, dict):
            return
        if node.get("type") == "object":
            node["additionalProperties"] = False
            node.pop("required", None)
            node["required"] = list(node.get("properties", {}))
        for v in node.values():
            _fix(v)

    _fix(schema)
    return schema


class GroqClient(LLMClient):
    def __init__(self, *, log_path, model="openai/gpt-oss-120b", **kwargs):
        super().__init__(log_path=log_path, **kwargs)
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY não definida")
        self.client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=api_key)
        self.model = model

    def _complete(self, call_point: CallPoint, text: str, schema: dict, think: bool) -> str:
        groq_schema = sanitize_for_groq(schema)
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": text},
                    {"role": "user", "content": "Preencha o formulário."},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": call_point.value,
                        "schema": groq_schema,
                        "strict": True,
                    },
                },
                temperature=0,
            )
            return response.choices[0].message.content
        except Exception as e:
            raise LLMError(f"Groq [{call_point.value}]: {type(e).__name__}: {e}") from e