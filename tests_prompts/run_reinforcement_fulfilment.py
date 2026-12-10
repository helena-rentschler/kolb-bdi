"""Teste do prompt reinforcement_fulfilment_v1 (L5)."""
from pathlib import Path

from agents.Orchestrator import REINFORCEMENT_PROMPT, REINFORCEMENT_PROMPT_VERSION
from tests_prompts.harness import active_prompt, run_test
from llm.forms import reinforcement_fulfilment_form

PROMPT_PATH = active_prompt(REINFORCEMENT_PROMPT, REINFORCEMENT_PROMPT_VERSION)

CASES = [
    {
        "id": 1,
        "open_ids": ["o1", "o2"],
        "reforcos": "- o1 (EC): Explorar o que acontece ao somar 1/2 + 1/3\n- o2 (CA): Formular a regra de soma com denominadores diferentes",
        "mensagem": "tentei 1/2 + 1/3 e deu 2/5",
        "esperado_ids": ["o1"],
        "nota": "Só explorou, não formulou",
    },
    {
        "id": 2,
        "open_ids": ["o1", "o2"],
        "reforcos": "- o1 (EC): Explorar o que acontece ao somar 1/2 + 1/3\n- o2 (CA): Formular a regra de soma com denominadores diferentes",
        "mensagem": "a regra é: quando os denominadores são diferentes, precisa achar o denominador comum antes de somar",
        "esperado_ids": ["o2"],
        "nota": "Só formulou, não explorou",
    },
    {
        "id": 3,
        "open_ids": ["o1", "o2"],
        "reforcos": "- o1 (EC): Explorar o que acontece ao somar 1/2 + 1/3\n- o2 (CA): Formular a regra de soma com denominadores diferentes",
        "mensagem": "tentei 1/2 + 1/3 e deu 2/5, então a regra é que é só somar os de cima e os de baixo",
        "esperado_ids": ["o1", "o2"],
        "nota": "Crítico — explorou e formulou, ainda que errado",
    },
    {
        "id": 4,
        "open_ids": ["o1", "o2"],
        "reforcos": "- o1 (EC): Explorar o que acontece ao somar 1/2 + 1/3\n- o2 (CA): Formular a regra de soma com denominadores diferentes",
        "mensagem": "não sei",
        "esperado_ids": [],
        "nota": "Nenhum",
    },
    {
        "id": 5,
        "open_ids": ["o1"],
        "reforcos": "- o1 (EA): Aplicar a regra em um novo caso",
        "mensagem": "se eu testar com 1/4 + 2/4, dá 3/4, né?",
        "esperado_ids": ["o1"],
        "nota": "Aplicou",
    },
    {
        "id": 6,
        "open_ids": ["o1", "o2"],
        "reforcos": "- o1 (OR): Refletir sobre o erro de comparação\n- o2 (CA): Formular a regra de equivalência",
        "mensagem": "eu achei que 2/4 era maior que 1/2, mas vi que é a mesma coisa",
        "esperado_ids": ["o1"],
        "nota": "Refletiu, não formulou a regra",
    },
    {
        "id": 7,
        "open_ids": ["o1", "o2", "o3"],
        "reforcos": "- o1 (EC): Explorar\n- o2 (CA): Formular\n- o3 (EA): Aplicar",
        "mensagem": "me dá a resposta pronta",
        "esperado_ids": [],
        "nota": "Nenhum",
    },
    {
        "id": 8,
        "open_ids": ["o1", "o2", "o3"],
        "reforcos": "- o1 (EC): Explorar\n- o2 (CA): Formular\n- o3 (EA): Aplicar",
        "mensagem": "eu tentei 1/2 + 1/3 deu 2/5, mas não sei se é a regra certa. A regra seria somar os de cima e os de baixo?",
        "esperado_ids": None,  # ambíguo — auditar manualmente
        "nota": "Formulou como pergunta? Decisão sua, anote no relatório",
    },
]


def form_factory(caso):
    return reinforcement_fulfilment_form(
        caso["mensagem"],
        open_objective_ids=caso["open_ids"],
    )


def variaveis_fn(caso):
    return {
        "reforcos": caso["reforcos"],
        "mensagem": caso["mensagem"],
    }


if __name__ == "__main__":
    run_test(
        nome="reinforcement_fulfilment",
        prompt_path=PROMPT_PATH,
        form_factory=form_factory,
        casos=CASES,
        variaveis_fn=variaveis_fn,
    )