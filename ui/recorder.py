"""Grava cada sessão em logs/sessoes/<início>/ para depurar depois, sem a interface aberta.

- `eventos.jsonl`: uma linha por evento, em ordem: mensagem do chat, chamada ao LLM (registro
  completo do LLMClient), aviso de agente (`self.print`), mudança de objetivo atual e de trilha.
- `chat.md`: a mesma linha do tempo, legível, reescrita a cada gravação.
- `sessao.json`: modelo, flags e commit da execução.
"""
from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .session import Snapshot
from .trace import AgentNotes, CallLogReader, agent_of, call_title

SESSIONS_DIR = Path(__file__).resolve().parent.parent / "logs" / "sessoes"
FLUSH_SECONDS = 1.0


def tree_lines(tree) -> list[str]:
    """A trilha inteira como texto: uma linha por objetivo, com fase e situação, indentada."""
    lines: list[str] = []

    def walk(objective, depth: int) -> None:
        for child in objective.children:
            lines.append(f"{'  ' * depth}- [{child.kolb_phase}] {child.status} {child.id}: {child.description}")
            walk(child, depth + 1)

    walk(tree, 0)
    return lines


def _speech(call: dict) -> str:
    try:
        output = json.loads(call.get("output") or "")
    except json.JSONDecodeError:
        return ""
    if not isinstance(output, dict):
        return ""
    parts = [output.get(k, "") for k in ("reconhecimento", "situacao", "pergunta")]
    return " ".join(p for p in parts if p) or str(output.get("text", ""))


class SessionRecorder:
    def __init__(
        self,
        folder: Path,
        read_snapshot: Callable[[], Snapshot],
        calls: CallLogReader,
        notes: AgentNotes,
        meta: dict,
    ) -> None:
        self.folder = folder
        self.read_snapshot = read_snapshot
        self.calls = calls
        self.notes = notes
        self._notes_seen = 0
        self._messages_seen: set[int] = set()
        self._goal: str | None = None
        self._tree: list[str] = []
        self._timeline: list[str] = []
        self._lock = threading.Lock()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "sessao.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def flush(self) -> None:
        with self._lock:
            events = [*self._note_events(), *self._call_events(), *self._snapshot_events()]
            if not events:
                return
            with (self.folder / "eventos.jsonl").open("a", encoding="utf-8") as file:
                for event in events:
                    file.write(json.dumps(event, ensure_ascii=False) + "\n")
            self._timeline += [_line(event) for event in events]
            (self.folder / "chat.md").write_text(
                "# Sessão " + self.folder.name + "\n\n" + "\n".join(self._timeline) + "\n", encoding="utf-8"
            )

    def run(self, stop: threading.Event) -> None:
        while not stop.wait(FLUSH_SECONDS):
            self.flush()
        self.flush()

    def _note_events(self) -> list[dict]:
        new, self._notes_seen = self.notes.since(self._notes_seen)
        return [
            {"hora": _iso(note.at), "tipo": "aviso", "agente": note.agent, "texto": note.text} for note in new
        ]

    def _call_events(self) -> list[dict]:
        return [
            {"hora": _iso(time.time()), "tipo": "chamada_llm", "agente": agent_of(call), "chamada": call}
            for call in self.calls.new_calls()
        ]

    def _snapshot_events(self) -> list[dict]:
        try:
            snapshot = self.read_snapshot()
            tree = tree_lines(snapshot.tree)
            goal = snapshot.current_goal
        except (RuntimeError, KeyError):
            return []  # o MASPY mudou o ambiente no meio da leitura; a próxima gravação pega
        now = _iso(time.time())
        events = []
        for line in snapshot.messages:
            if line.id not in self._messages_seen:
                self._messages_seen.add(line.id)
                role = "aluno" if line.from_student else "tutor"
                events.append({"hora": now, "tipo": "mensagem", "papel": role, "id": line.id, "texto": line.text})
        if tree != self._tree:
            self._tree = tree
            events.append({"hora": now, "tipo": "trilha", "linhas": tree})
        goal_id = getattr(goal, "id", None)
        if goal_id != self._goal:
            self._goal = goal_id
            events.append({
                "hora": now, "tipo": "objetivo_atual", "id": goal_id,
                "descricao": getattr(goal, "description", None), "fase": getattr(goal, "kolb_phase", None),
            })
        return events


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at).isoformat(timespec="seconds")


def _line(event: dict) -> str:
    clock = event["hora"][11:]
    kind = event["tipo"]
    if kind == "mensagem":
        who = "ALUNO" if event["papel"] == "aluno" else "TUTOR"
        return f"\n**{clock} {who}:** {event['texto']}\n"
    if kind == "aviso":
        return f"- {clock} [{event['agente']}] {event['texto']}"
    if kind == "chamada_llm":
        call = event["chamada"]
        speech = _speech(call) if call.get("call_point") == "L8" else ""
        error = f" — erro: {call['error'][:300]}" if call.get("error") else ""
        return f"- {clock} [{event['agente']}] {call_title(call)}{error}" + (f" — fala: {speech}" if speech else "")
    if kind == "objetivo_atual":
        return f"- {clock} objetivo atual: [{event['fase']}] {event['id']}: {event['descricao']}"
    return f"- {clock} trilha:\n" + "\n".join(f"    {line}" for line in event["linhas"])


def start_recording(
    read_snapshot: Callable[[], Snapshot], calls: CallLogReader, notes: AgentNotes, meta: dict
) -> threading.Event:
    """Grava em segundo plano até o evento devolvido ser ligado."""
    folder = SESSIONS_DIR / datetime.now().strftime("%Y-%m-%d_%H%M%S")
    recorder = SessionRecorder(folder, read_snapshot, calls, notes, meta)
    stop = threading.Event()
    threading.Thread(target=recorder.run, args=(stop,), daemon=True, name="session-recorder").start()
    return stop
