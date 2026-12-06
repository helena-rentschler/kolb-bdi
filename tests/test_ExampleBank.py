"""O embedding é falso e o HTTP é substituído: nenhum teste fala com um servidor."""

import io
import json
import urllib.request

import pytest

from llm.Embedder import FakeEmbedder, OllamaEmbedder
from llm.ExampleBank import KINDS, Example, ExampleBank, load_examples
from llm.LLMClient import LLMError
from cognitive_environment.ObjectiveTree import KOLB_PHASES

EXAMPLES = [
    Example("EC", "new_objective", "Divida uma pizza em 8 fatias iguais e conte as fatias comidas."),
    Example("EC", "new_objective", "Reparta 12 balas entre 4 amigos em partes iguais."),
    Example("EC", "new_objective", "Dobre uma folha de papel ao meio e observe as partes."),
    Example("EC", "insist", "Olhe de novo a pizza de 8 fatias e conte as fatias."),
    Example("OR", "new_objective", "Compare duas pizzas e diga o que muda entre elas."),
]


@pytest.fixture
def bank():
    return ExampleBank(EXAMPLES, FakeEmbedder())


def test_filtra_por_fase_e_kind(bank):
    found = bank.search("pizza", phase="EC", kind="insist", k=5)
    assert found == [EXAMPLES[3]]
    assert bank.search("pizza", phase="EA", kind="insist") == []
    assert bank.search("pizza", phase="OR", kind="insist") == []


def test_devolve_no_maximo_k(bank):
    assert len(bank.search("pizza", phase="EC", kind="new_objective", k=2)) == 2
    assert bank.search("pizza", phase="EC", kind="new_objective", k=0) == []


def test_ordena_pelo_mais_parecido(bank):
    top = bank.search("balas entre amigos", phase="EC", kind="new_objective", k=1)
    assert top == [EXAMPLES[1]]
    top = bank.search("dobrar papel", phase="EC", kind="new_objective", k=1)
    assert top == [EXAMPLES[2]]


def test_bm25_ignora_acentos_e_caixa():
    bank = ExampleBank(
        [Example("EC", "free", "Fração é uma PARTE do todo."), Example("EC", "free", "Outra coisa.")],
        FakeEmbedder(),
    )
    assert bank.search("fracao parte", phase="EC", kind="free", k=1)[0].text.startswith("Fração")


def test_densa_ajuda_quando_bm25_nao_acha():
    embedder = FakeEmbedder()
    bank = ExampleBank(EXAMPLES, embedder)
    assert bank.search("zzz", phase="EC", kind="new_objective", k=3)  # sem palavra em comum


def test_indice_e_consulta_usam_o_mesmo_embedder():
    embedder = FakeEmbedder()
    bank = ExampleBank(EXAMPLES, embedder)
    bank.search("pizza", phase="EC", kind="insist")
    assert embedder.calls[0] == [e.text for e in EXAMPLES]
    assert embedder.calls[1] == ["pizza"]


def test_banco_vazio():
    assert ExampleBank([], FakeEmbedder()).search("x", phase="EC", kind="free") == []


def test_exemplos_versionados_sao_validos():
    examples = load_examples()
    assert examples
    assert {e.phase for e in examples} <= set(KOLB_PHASES)
    assert {e.kind for e in examples} <= set(KINDS)
    assert all(e.text.strip() for e in examples)
    bank = ExampleBank(examples, FakeEmbedder())
    assert bank.search("pizza em fatias", phase="EC", kind="new_objective", k=2)


def test_rejeita_fase_ou_kind_desconhecidos(tmp_path):
    path = tmp_path / "x.json"
    path.write_text(json.dumps([{"phase": "XX", "kind": "free", "text": "a"}]), encoding="utf-8")
    with pytest.raises(ValueError):
        load_examples(path)
    path.write_text(json.dumps([{"phase": "EC", "kind": "nada", "text": "a"}]), encoding="utf-8")
    with pytest.raises(ValueError):
        load_examples(path)


def test_fake_embedder_e_deterministico():
    a, b = FakeEmbedder(), FakeEmbedder()
    assert a.embed(["meio inteiro"]) == b.embed(["meio inteiro"])


class Server:
    def __init__(self, reply):
        self.reply = reply
        self.requests = []

    def urlopen(self, request, timeout):
        self.requests.append((request.full_url, json.loads(request.data)))
        if isinstance(self.reply, Exception):
            raise self.reply
        return io.BytesIO(json.dumps(self.reply).encode())


def test_ollama_embedder_usa_api_embed_com_o_modelo_configurado(monkeypatch):
    server = Server({"embeddings": [[1, 0], [0, 1]]})
    monkeypatch.setattr(urllib.request, "urlopen", server.urlopen)
    embedder = OllamaEmbedder(model="qwen3-embedding:0.6b", url="http://h:1/")
    assert embedder.embed(["a", "b"]) == [[1.0, 0.0], [0.0, 1.0]]
    assert server.requests == [
        ("http://h:1/api/embed", {"model": "qwen3-embedding:0.6b", "input": ["a", "b"]})
    ]


@pytest.mark.parametrize("reply", [OSError("fora do ar"), {"erro": 1}, {"embeddings": [[1]]}])
def test_ollama_embedder_falha_vira_llm_error(monkeypatch, reply):
    monkeypatch.setattr(urllib.request, "urlopen", Server(reply).urlopen)
    with pytest.raises(LLMError):
        OllamaEmbedder().embed(["a", "b"])
