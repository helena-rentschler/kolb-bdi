"""`check_test_case(input, property)`: confere se um exemplo tem a propriedade que a fala afirma.

Cada assunto registra as propriedades que sabe verificar (uma conta simples, nunca execução de
código). O que não está no registro, ou que vem malformado, é "não verificável", e a fala não
pode afirmar nada que não tenha sido conferido.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from cognitive_environment.mock_data import DATA_DIR

TestCase = Mapping[str, Any]
PropertyCheck = Callable[[TestCase], bool]
"""Devolve se a propriedade vale; levanta `ValueError` se o exemplo não puder ser conferido."""

PROPERTIES_FILE = "test_properties.json"


class CheckStatus(str, Enum):
    TRUE = "verdadeira"
    FALSE = "falsa"
    UNVERIFIABLE = "nao_verificavel"


@dataclass(frozen=True)
class CheckResult:
    status: CheckStatus
    reason: str = ""

    @property
    def verified(self) -> bool:
        return self.status is not CheckStatus.UNVERIFIABLE


@dataclass(frozen=True)
class PropertySpec:
    name: str
    description: str
    fields: tuple[str, ...]


class TestCaseChecker:
    __test__ = False  # o nome começa com "Test": o pytest não deve coletá-la

    def __init__(
        self, subject: str, specs: list[PropertySpec], checks: Mapping[str, PropertyCheck]
    ) -> None:
        missing = [spec.name for spec in specs if spec.name not in checks]
        if missing:
            raise ValueError(f"Propriedades sem verificação em {subject}: {missing}")
        self.subject = subject
        self.specs = {spec.name: spec for spec in specs}
        self._checks = dict(checks)

    def check_test_case(self, input: TestCase, property: str) -> CheckResult:
        check = self._checks.get(property) if property in self.specs else None
        if check is None:
            return CheckResult(CheckStatus.UNVERIFIABLE, f"propriedade desconhecida: {property}")
        try:
            holds = check(input)
        except (ValueError, KeyError, TypeError, ZeroDivisionError) as failure:
            return CheckResult(CheckStatus.UNVERIFIABLE, f"exemplo malformado: {failure}")
        return CheckResult(CheckStatus.TRUE if holds else CheckStatus.FALSE)

    def tool_spec(self) -> dict[str, Any]:
        """Definição para *tool calling*, com as propriedades do assunto como `enum`."""
        catalog = "; ".join(
            f"{s.name} ({', '.join(s.fields)}): {s.description}" for s in self.specs.values()
        )
        return {
            "type": "function",
            "function": {
                "name": "check_test_case",
                "description": (
                    "Confere se o exemplo que você vai propor ao aluno tem a propriedade "
                    f"afirmada. Propriedades: {catalog}."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "property": {"type": "string", "enum": list(self.specs)},
                        "input": {"type": "object"},
                    },
                    "required": ["property", "input"],
                },
            },
        }

    def call_tool(self, arguments: Mapping[str, Any]) -> dict[str, str]:
        """Executa uma chamada de ferramenta do LLM e devolve a resposta serializável."""
        result = self.check_test_case(arguments.get("input") or {}, str(arguments.get("property", "")))
        return {"status": result.status.value, "reason": result.reason}


def load_checker(subject: str, data_dir: Path = DATA_DIR) -> TestCaseChecker:
    from . import fracoes

    registry = {"fracoes": fracoes.CHECKS}
    if subject not in registry:
        raise ValueError(f"Assunto sem verificações: {subject}")
    raw = json.loads((Path(data_dir) / subject / PROPERTIES_FILE).read_text(encoding="utf-8"))
    specs = [
        PropertySpec(item["name"], item["description"], tuple(item["fields"]))
        for item in raw["properties"]
    ]
    return TestCaseChecker(subject, specs, registry[subject])
