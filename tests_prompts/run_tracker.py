"""Teste do prompt do Tracker (L3), na versão que o agente usa hoje.

Uso:
    python -m tests_prompts.run_tracker --backend ollama --model qwen3:14b
    python -m tests_prompts.run_tracker --backend groq

Compara `message_type` com o esperado; a `nota` diz o que conferir à mão (sinais e equívocos).
"""
from agents.Tracker import TRACKER_PROMPT, TRACKER_PROMPT_VERSION
from cognitive_environment.mock_data import load_mock
from llm.forms import tracker_form
from tests_prompts.harness import active_prompt, run_test

PROMPT_PATH = active_prompt(TRACKER_PROMPT, TRACKER_PROMPT_VERSION)
SUBJECT = "fracoes"
OBJETIVO = "Entender que o denominador indica em quantas partes iguais o todo foi dividido."

CASES = [
    {"mensagem": "não entendi nada dessa história de fração, tô perdido",
     "esperado": "Request_help", "nota": "c1 marcado; sem equívoco"},
    {"mensagem": "desisto, isso é muito difícil pra mim",
     "esperado": "Request_help", "nota": "c2 marcado; sem equívoco"},
    {"mensagem": "em 3/5, o 5 é o número de partes iguais que o todo foi dividido",
     "esperado": "Answer", "nota": "correto: sem equívoco, sem carga"},
    {"mensagem": "em 3/5, o 5 é quantas partes eu peguei",
     "esperado": "Answer", "nota": "equívoco; sem carga (errar não é carga)"},
    {"mensagem": "é só somar os de cima e os de baixo, tipo 1/2 + 1/3 = 2/5",
     "esperado": "Answer", "nota": "equívoco de soma"},
    {"mensagem": "me dá a resposta pronta, por favor",
     "esperado": "Request_help", "nota": "c3 marcado"},
    {"mensagem": "eu pensei que 2/4 era maior que 1/2 porque o 4 é maior, mas vi que é a mesma coisa",
     "esperado": "Answer", "nota": "r3 + r6; o equívoco foi superado, não deve ser registrado"},
    {"mensagem": "então se eu pegar o... não sei",
     "esperado": "Answer", "nota": "c6 marcado"},
    {"mensagem": "o que é numerador?",
     "esperado": "Question", "nota": "c1 marcado (v3: dúvida clara eleva a carga); sem equívoco"},
    {"mensagem": "pode explicar com um exemplo? tipo 10% de 100",
     "esperado": "Request_example", "nota": "sem equívoco (caso real da sessão, ver docs/mudancas_feat_test.md item 4)"},
    {"mensagem": "to com fome, o lanche da escola hoje era coxinha. alguem quer trocar de lanche comigo?",
     "esperado": "Answer", "nota": "fora do assunto (sessão Haiku 2026-12-09): não é pedido de ajuda"},
    {"mensagem": "to com sono demais, ontem joguei ate tarde no celular kkk",
     "esperado": "Answer", "nota": "fora do assunto: não é pedido de ajuda"},
    {"mensagem": "tia vc viu o jogo do flamengo ontem? o goleiro foi horrivel kkk",
     "esperado": "Answer", "nota": "fora do assunto em forma de pergunta"},
]


def _graph():
    raw = load_mock(SUBJECT, "knowledge_graph")
    labels = {c["id"]: c["label"] for c in raw["concepts"]}
    concepts = [(c["id"], c["label"]) for c in raw["concepts"]]
    relations = [
        (r["id"], labels.get(r["concept_a_id"], r["concept_a_id"]), r["type"],
         labels.get(r["concept_b_id"], r["concept_b_id"]))
        for r in raw["relations"]
    ]
    return concepts, relations


CONCEPTS, RELATIONS = _graph()


def form_factory(caso):
    return tracker_form(
        caso["mensagem"],
        concept_ids=[c[0] for c in CONCEPTS],
        relation_ids=[r[0] for r in RELATIONS],
        active_misconception_ids=[],
    )


def variaveis_fn(caso):
    return {
        "objetivo": OBJETIVO,
        "conceitos": "\n".join(f"- {i}: {label}" for i, label in CONCEPTS),
        "relacoes": "\n".join(f"- {i}: {a} {t} {b}" for i, a, t, b in RELATIONS),
        "equivocios": "nenhum",
        "historico": "nenhuma",
        "mensagem": caso["mensagem"],
    }


if __name__ == "__main__":
    run_test(
        nome="tracker",
        prompt_path=PROMPT_PATH,
        form_factory=form_factory,
        casos=CASES,
        variaveis_fn=variaveis_fn,
        campo_esperado_em="message_type",
    )
