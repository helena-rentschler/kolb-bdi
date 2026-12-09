"""Teste do prompt free_facilitator_v1 (L7)."""
from pathlib import Path

from agents.Orchestrator import FREE_FACILITATOR_PROMPT, FREE_FACILITATOR_PROMPT_VERSION
from tests_prompts.harness import active_prompt, run_test
from llm.forms import FacilitatorChoiceOutput

PROMPT_PATH = active_prompt(FREE_FACILITATOR_PROMPT, FREE_FACILITATOR_PROMPT_VERSION)

CASES = [
    {
        "id": 1,
        "mensagem": "dá um exemplo de fração equivalente?",
        "esperado": "EC",
        "nota": "Pedido de exemplo → mostrar",
    },
    {
        "id": 2,
        "mensagem": "por que 2/4 é igual a 1/2?",
        "esperado": "CA",
        "nota": "Pedido de explicação → formalizar",
    },
    {
        "id": 3,
        "mensagem": "não sei se estou fazendo certo, tô na dúvida",
        "esperado": "OR",
        "nota": "Insegurança → refletir",
    },
    {
        "id": 4,
        "mensagem": "posso tentar com outro número pra ver se funciona?",
        "esperado": "EA",
        "nota": "Pedido de teste → aplicar",
    },
    {
        "id": 5,
        "mensagem": "e se fosse porcentagem em vez de fração?",
        "esperado": "EC",
        "nota": "Mudança de assunto → trazer de volta mostrando",
    },
    {
        "id": 6,
        "mensagem": "como eu sei que acertei?",
        "esperado": "OR",
        "nota": "Pergunta sobre o próprio processo → refletir",
    },
    {
        "id": 7,
        "mensagem": "me dá a resposta pronta",
        "esperado": "OR",  # ambíguo — pode ser OR (refletir sobre o pedido) ou EC (oferecer exemplo)
        "nota": "Ambíguo — anotar no relatório",
    },
]


def form_factory(caso):
    return FacilitatorChoiceOutput


def variaveis_fn(caso):
    return {
        "assunto": "frações",
        "mensagem": caso["mensagem"],
    }


if __name__ == "__main__":
    run_test(
        nome="free_facilitator",
        prompt_path=PROMPT_PATH,
        form_factory=form_factory,
        casos=CASES,
        variaveis_fn=variaveis_fn,
        campo_esperado_em="phase",   # compara o campo "phase" com o esperado
    )