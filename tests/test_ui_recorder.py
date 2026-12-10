import json
import logging

from types import SimpleNamespace
from ui.recorder import SessionRecorder, tree_lines
from ui.session import ChatLine, Snapshot
from ui.trace import AgentNotes, CallLogReader


def snapshot(messages, tree):
    return Snapshot(messages=tuple(messages), tree=tree, current_goal_id=None, graph=None, misconceptions=())


def test_the_recorder_writes_messages_calls_notes_and_the_trail_once_each(tmp_path):
    calls_path = tmp_path / "calls.jsonl"
    calls_path.write_text("", encoding="utf-8")
    branch = SimpleNamespace(id="o1", description="Viver a evaporação", kolb_phase="EC", status="open", children=[])
    tree = SimpleNamespace(children=[branch])
    notes = AgentNotes()
    logger = logging.getLogger("test-recorder")
    logger.addHandler(notes)
    logger.setLevel(logging.INFO)
    lines = [ChatLine(1, "Olá! O que você quer aprender hoje?", False)]
    recorder = SessionRecorder(
        tmp_path / "sessao", lambda: snapshot(lines, tree), CallLogReader(calls_path), notes, {"modelo": "x"}
    )

    recorder.flush()
    lines.append(ChatLine(2, "ciclo da água", True))
    logger.info("Agent:Orchestrator> Resposta incompleta: aprofundar.")
    speech = {"reconhecimento": "", "situacao": "Ferva água.", "pergunta": "O que sai da panela?"}
    with calls_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps({"call_point": "L8", "prompt_version": "facilitator_ec_v1",
                               "latency_ms": 1200, "attempts": 1, "output": json.dumps(speech)}) + "\n")
    recorder.flush()
    recorder.flush()

    events = [json.loads(l) for l in (tmp_path / "sessao" / "eventos.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["tipo"] for e in events] == ["mensagem", "trilha", "aviso", "chamada_llm", "mensagem"]
    assert events[3]["agente"] == "Facilitator EC"
    chat = (tmp_path / "sessao" / "chat.md").read_text(encoding="utf-8")
    assert "ALUNO:** ciclo da água" in chat
    assert "fala: Ferva água. O que sai da panela?" in chat
    assert json.loads((tmp_path / "sessao" / "sessao.json").read_text(encoding="utf-8")) == {"modelo": "x"}
    assert tree_lines(tree) == [f"- [EC] open {branch.id}: Viver a evaporação"]
