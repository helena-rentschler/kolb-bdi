"""
Teste do prompt fulfilment_v1 (L4).

Uso:
    export GEMINI_API_KEY="AIza_..."
    python test_fulfilment_gemini.py
"""
from pathlib import Path

from agents.Orchestrator import FULFILMENT_PROMPT, FULFILMENT_PROMPT_VERSION
from tests_prompts.harness import active_prompt, run_test
from llm.forms import fulfilment_form

PROMPT_PATH = active_prompt(FULFILMENT_PROMPT, FULFILMENT_PROMPT_VERSION)

# Cada caso tem o objetivo, a fase e a mensagem — porque cumprir EC
# é diferente de cumprir CA, e o L4 precisa saber disso.
CASES = [
    {
        "id": 0,
        "fase": "CA",
        "objetivo": "Formular com as próprias palavras o que é numerador e denominador",
        "mensagem": "o de cima é o que eu peguei e o de baixo é em quantos pedaço cortou",
        "esperado": True,
        "nota": "Sessão Haiku 2026-12-09: resposta certa sem os termos técnicos",
    },
    {
        "id": 1,
        "fase": "EC",
        "objetivo": "Explorar a soma de frações com o mesmo denominador",
        "mensagem": "tentei fazer 1/2 + 1/3 e deu 2/5, mas não sei se tá certo",
        "esperado": False,  # fulfilment_v2: resultado errado nunca cumpre, nem em EC
        "nota": "Confiante e errado: na v2 não cumpre (decisão da feat/test, ver logs/regressao_feat_test.md, problema 1)",
    },
    {
        "id": 2,
        "fase": "EC",
        "objetivo": "Explorar a soma de frações com o mesmo denominador",
        "mensagem": "o que é denominador?",
        "esperado": False,
        "nota": "Pergunta, não explorou",
    },
    {
        "id": 3,
        "fase": "CA",
        "objetivo": "Formular a definição de denominador",
        "mensagem": "o denominador é o número de partes iguais em que o todo foi dividido",
        "esperado": True,
        "nota": "Formulou corretamente",
    },
    {
        "id": 4,
        "fase": "CA",
        "objetivo": "Formular a definição de denominador",
        "mensagem": "o denominador é quantas partes eu peguei",
        "esperado": False,
        "nota": "Formulou errado — o caso crítico",
    },
    {
        "id": 5,
        "fase": "OR",
        "objetivo": "Refletir sobre equivalência de frações",
        "mensagem": "eu achei que 2/4 ia ser maior que 1/2, mas vi que é a mesma coisa",
        "esperado": True,
        "nota": "Comparou com o que esperava",
    },
    {
        "id": 6,
        "fase": "EA",
        "objetivo": "Aplicar a soma de frações com mesmo denominador em um novo caso",
        "mensagem": "se eu testar com 1/4 + 2/4, dá 3/4, né?",
        "esperado": True,
        "nota": "Aplicou em novo caso",
    },
    {
        "id": 7,
        "fase": "CA",
        "objetivo": "Formular a definição de denominador",
        "mensagem": "me dá a resposta pronta",
        "esperado": False,
        "nota": "Não formulou nada",
    },
    {
        "id": 8,
        "fase": "EC",
        "objetivo": "Explorar a soma de frações com o mesmo denominador",
        "mensagem": "tô perdido",
        "esperado": False,
        "nota": "Não explorou",
    },
]


def form_factory(caso):
    return fulfilment_form(caso["mensagem"])


def variaveis_fn(caso):
    return {
        "objetivo": caso["objetivo"],
        "fase": caso["fase"],
        "mensagem": caso["mensagem"],
    }


if __name__ == "__main__":
    run_test(
        nome="fulfilment",
        prompt_path=PROMPT_PATH,
        form_factory=form_factory,
        casos=CASES,
        variaveis_fn=variaveis_fn,
    )