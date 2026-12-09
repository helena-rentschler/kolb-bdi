import json
import logging

from ui.trace import AgentNotes, CallLogReader, agent_of, call_title, pretty


def test_each_call_point_goes_to_the_box_of_its_agent():
    assert agent_of({"call_point": "L3"}) == "Tracker"
    assert agent_of({"call_point": "L4"}) == "Orchestrator"
    assert agent_of({"call_point": "L8", "prompt_version": "facilitator_or_v1"}) == "Facilitator OR"
    assert agent_of({"call_point": "L8J"}) == "Juiz da fala"


def test_the_title_sums_up_point_kind_time_attempts_and_error():
    call = {"call_point": "L8", "input": "- Tipo de fala: deepen\n", "latency_ms": 5960, "attempts": 2, "error": "x"}

    assert call_title(call) == "L8 · deepen · 6.0 s · 2 tentativas · ERRO"
    assert call_title({"call_point": "L4", "latency_ms": 400, "attempts": 1}) == "L4 · 0.4 s"


def test_pretty_indents_json_and_keeps_other_text():
    assert pretty('{"a": 1}') == '{\n  "a": 1\n}'
    assert pretty("lixo") == "lixo"
    assert pretty(None) == "(sem resposta)"


def test_the_reader_returns_only_complete_lines_written_after_its_start(tmp_path):
    path = tmp_path / "calls.jsonl"
    path.write_text(json.dumps({"call_point": "L1"}) + "\n", encoding="utf-8")
    reader = CallLogReader(path)

    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"call_point": "L2"}) + "\n" + '{"call_point": "L3"')
    assert reader.new_calls() == [{"call_point": "L2"}]

    with path.open("a", encoding="utf-8") as file:
        file.write("}\n")
    assert reader.new_calls() == [{"call_point": "L3"}]
    assert reader.new_calls() == []


def test_agent_notes_keep_the_agent_prints_without_colors():
    notes = AgentNotes()
    logger = logging.getLogger("test-notes")
    logger.addHandler(notes)
    logger.setLevel(logging.INFO)

    logger.info("\x1b[93mAgent:Facilitator_EC> Fala reprovada (tentativa 1): use no máximo 3 frases\x1b[0m")
    logger.info("Environment:Cognitive> outra coisa")
    logger.info("Agent:Orchestrator> Doesn't have Plan with gain:Goal handle_message((4, 'Answer'))[self]")

    (note,), seen = notes.since(0)
    assert (note.agent, note.text) == ("Facilitator_EC", "Fala reprovada (tentativa 1): use no máximo 3 frases")
    assert notes.since(seen) == ([], 1)
