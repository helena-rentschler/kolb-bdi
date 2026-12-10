"""O HTTP é substituído: nenhum teste fala com um servidor."""

import io
import json
import urllib.error
import urllib.request

import pytest
from pydantic import BaseModel

from llm.LLMClient import CallPoint, LLMError
from llm.OllamaClient import OllamaClient


class Fulfilment(BaseModel):
    fulfilled: bool


class Server:
    def __init__(self):
        self.requests = []
        self.reply: bytes | Exception = json.dumps(
            {"message": {"role": "assistant", "content": '{"fulfilled": true}'}}
        ).encode()

    def urlopen(self, request, timeout):
        self.requests.append((request.full_url, json.loads(request.data)))
        if isinstance(self.reply, Exception):
            raise self.reply
        return io.BytesIO(self.reply)


@pytest.fixture
def server(monkeypatch):
    server = Server()
    monkeypatch.setattr(urllib.request, "urlopen", server.urlopen)
    return server


@pytest.fixture
def client_for(tmp_path):
    (tmp_path / "fulfilment_v1.md").write_text("Mensagem: $mensagem", encoding="utf-8")

    def build(**options):
        return OllamaClient(log_path=tmp_path / "calls.jsonl", prompts_dir=tmp_path, **options)

    return build


def ask(client, **options):
    return client.ask(
        CallPoint.L4,
        Fulfilment,
        message_id=1,
        prompt_name="fulfilment",
        version=1,
        variables={"mensagem": "somei"},
        **options,
    )


def test_it_asks_ollama_for_the_form_as_a_json_schema(server, client_for):
    assert ask(client_for()) == Fulfilment(fulfilled=True)

    ((url, body),) = server.requests
    assert url == "http://localhost:11434/api/chat"
    assert body == {
        "model": "qwen3:8b",
        "messages": [{"role": "user", "content": "Mensagem: somei"}],
        "format": Fulfilment.model_json_schema(),
        "think": False,
        "stream": False,
        "keep_alive": "30m",
    }


def test_model_and_server_are_configuration(server, client_for):
    ask(client_for(model="qwen3:4b", url="http://outra-maquina:11434/"))

    ((url, body),) = server.requests
    assert url == "http://outra-maquina:11434/api/chat"
    assert body["model"] == "qwen3:4b"


def test_reasoning_is_switched_per_call(server, client_for):
    client = client_for()

    ask(client, think=True)
    ask(client)

    assert [body["think"] for _, body in server.requests] == [True, False]


def test_the_reason_ollama_gives_for_an_http_error_is_in_the_message(monkeypatch, client_for):
    def urlopen(request, timeout):
        body = io.BytesIO(b'{"error": "model \'qwen3:8b\' not found"}')
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, body)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)

    with pytest.raises(LLMError, match="model 'qwen3:8b' not found"):
        ask(client_for())


@pytest.mark.parametrize(
    "reply",
    [urllib.error.URLError("conexão recusada"), TimeoutError(), b"<html>", b'{"error": "x"}'],
)
def test_server_failures_become_llm_errors_after_retrying(server, client_for, reply):
    server.reply = reply

    with pytest.raises(LLMError):
        ask(client_for())

    assert len(server.requests) == 2


def test_with_always_think_the_reasoning_goes_to_the_call_log(server, client_for, tmp_path):
    server.reply = json.dumps(
        {"message": {"role": "assistant", "content": '{"fulfilled": true}', "thinking": "O aluno somou."}}
    ).encode()

    assert ask(client_for(always_think=True)) == Fulfilment(fulfilled=True)

    ((_, body),) = server.requests
    assert body["think"] is True
    (record,) = map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
    assert record["thinking"] == "O aluno somou."


def test_without_reasoning_the_call_log_has_no_thinking_field(server, client_for, tmp_path):
    ask(client_for())

    (record,) = map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
    assert "thinking" not in record
