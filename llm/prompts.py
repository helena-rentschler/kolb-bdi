"""Prompts versionados, guardados em arquivos fora do código (`<nome>_v<versão>.md`).

As variáveis usam a sintaxe `$nome`, para que chaves de JSON e de código passem intactas.
Um cifrão literal se escreve `$$`.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


@dataclass(frozen=True)
class Prompt:
    id: str
    template: str

    def render(self, variables: Mapping[str, object]) -> str:
        return Template(self.template).substitute(variables)


def load_prompt(name: str, version: int, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    prompt_id = f"{name}_v{version}"
    path = Path(prompts_dir) / f"{prompt_id}.md"
    return Prompt(prompt_id, path.read_text(encoding="utf-8"))
