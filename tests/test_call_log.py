import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import BaseModel

from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint, LLMError


class Fulfilment(BaseModel):
    fulfilled: bool


def fake(tmp_path, responses) -> FakeLLM:
    (tmp_path / "fulfilment_v1.md").write_text("Mensagem: $mensagem", encoding="utf-8")
    return FakeLLM(responses, log_path=tmp_path / "logs" / "calls.jsonl", prompts_dir=tmp_path)


def ask(llm, message_id=7):
    return llm.ask(
        CallPoint.L4,
        Fulfilment,
        message_id=message_id,
        prompt_name="fulfilment",
        version=1,
        variables={"mensagem": "não sei"},
    )


def records(llm) -> list[dict]:
    return [json.loads(line) for line in llm.log_path.read_text(encoding="utf-8").splitlines()]


def test_each_call_is_one_line_with_what_was_asked_and_answered(tmp_path):
    llm = fake(tmp_path, {CallPoint.L4: ["lixo", '{"fulfilled": false}', '{"fulfilled": true}']})

    ask(llm, message_id=7)
    ask(llm, message_id=8)

    first, second = records(llm)
    assert first.pop("latency_ms") >= 0
    assert first == {
        "message_id": 7,
        "call_point": "L4",
        "prompt_version": "fulfilment_v1",
        "model": "fake",
        "input": "Mensagem: não sei",
        "output": '{"fulfilled": false}',
        "attempts": 2,
    }
    assert (second["message_id"], second["attempts"]) == (8, 1)


def test_a_failed_call_is_logged_with_its_last_output_and_error(tmp_path):
    llm = fake(tmp_path, {CallPoint.L4: "lixo"})

    with pytest.raises(LLMError):
        ask(llm)

    (record,) = records(llm)
    assert (record["output"], record["attempts"]) == ("lixo", 2)
    assert "Fulfilment" in record["error"]


def test_parallel_plans_do_not_mix_their_lines(tmp_path):
    llm = fake(tmp_path, {CallPoint.L4: {"fulfilled": True}})

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: ask(llm, n), range(40)))

    assert sorted(record["message_id"] for record in records(llm)) == list(range(40))
