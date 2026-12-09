"""Teste do prompt lacuna_phases_v1 (L6)."""
from pathlib import Path

from agents.Orchestrator import LACUNA_PROMPT, LACUNA_PROMPT_VERSION
from tests_prompts.harness import active_prompt, run_test
from llm.forms import LacunaPhasesOutput

PROMPT_PATH = active_prompt(LACUNA_PROMPT, LACUNA_PROMPT_VERSION)

CASES = [
    {
        "id": 1,
        "lacuna": "o aluno não demonstrou que o denominador indica em quantas partes iguais o todo foi dividido",
        "mensagem": "o denominador é quantas partes eu peguei",
        "esperado_plausivel": ["EC", "CA"],
        "nota": "Lacuna conceitual — mostrar e formalizar",
    },
    {
        "id": 2,
        "lacuna": "o aluno não demonstrou a relação entre numerador e denominador",
        "mensagem": "o 5 é o de cima, né?",
        "esperado_plausivel": ["EC", "OR", "CA"],
        "nota": "Lacuna relacional — mostrar, refletir, formalizar",
    },
    {
        "id": 3,
        "lacuna": "o aluno não aplicou a regra em um novo caso",
        "mensagem": "entendi a regra mas não sei usar",
        "esperado_plausivel": ["EC", "EA"],
        "nota": "Lacuna procedimental — mostrar e aplicar",
    },
    {
        "id": 4,
        "lacuna": "o aluno não formulou a regra de equivalência de frações",
        "mensagem": "2/4 é maior que 1/2 porque o 4 é maior",
        "esperado_plausivel": ["EC", "CA"],
        "nota": "Lacuna conceitual — mostrar e formalizar",
    },
    {
        "id": 5,
        "lacuna": "o aluno não refletiu sobre o próprio erro",
        "mensagem": "errei tudo, não sei por quê",
        "esperado_plausivel": ["EC", "OR"],
        "nota": "Lacuna de reflexão — mostrar e refletir",
    },
    {
        "id": 6,
        "lacuna": "lacuna vaga, aluno muito confuso",
        "mensagem": "não entendi nada",
        "esperado_plausivel": ["EC"],
        "nota": "Só mostrar — não adianta pedir abstração ainda",
    },
]


def form_factory(caso):
    # L6 não monta formulário por caso — a classe é fixa
    return LacunaPhasesOutput


def variaveis_fn(caso):
    return {
        "objetivo": caso.get("objetivo", "Entender o que o numerador e o denominador indicam numa fração."),
        "lacuna": caso["lacuna"],
        "mensagens": f"- {caso['mensagem']}",
        "mensagem": caso["mensagem"],
    }


if __name__ == "__main__":
    run_test(
        nome="lacuna",
        prompt_path=PROMPT_PATH,
        form_factory=form_factory,
        casos=CASES,
        variaveis_fn=variaveis_fn,
    )