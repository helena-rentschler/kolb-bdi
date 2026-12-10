"""O que a tela /debug mostra: as chamadas ao LLM de cada agente e os avisos do código.

As chamadas vêm do log JSONL do LLMClient, lido a partir de onde estava quando a sessão
abriu. Os avisos vêm do `self.print` dos agentes, que o MASPY também manda ao logger "maspy".
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

AGENT_OF_CALL = {
    "L1": "Tracker",
    "L3": "Tracker",
    "L2": "Orchestrator",
    "L4": "Orchestrator",
    "L5": "Orchestrator",
    "L6": "Orchestrator",
    "L7": "Orchestrator",
    "L8J": "Juiz da fala",
}
"""L8 vai para o Facilitator da fase, lida da versão do prompt (facilitator_ec_v1)."""

BOXES = (
    "Tracker",
    "Orchestrator",
    "Facilitator EC",
    "Facilitator OR",
    "Facilitator CA",
    "Facilitator EA",
    "Juiz da fala",
)

_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_MASPY_NOISE = ("Doesn't have Plan", "Does not contain", "Data_Type")
"""Avisos internos do MASPY (plano ou crença não encontrados), normais e sem decisão do tutor."""
_AGENT_LINE = re.compile(r"Agent:(\S+)> (.*)", re.DOTALL)


def agent_of(call: dict) -> str:
    if call.get("call_point") == "L8":
        phase = str(call.get("prompt_version", "")).split("_")[1:2]
        return f"Facilitator {phase[0].upper()}" if phase else "Facilitator"
    return AGENT_OF_CALL.get(call.get("call_point"), "Outros")


def end_of(path: Path) -> int:
    return path.stat().st_size if path.exists() else 0


def call_title(call: dict) -> str:
    """Resumo de uma chamada: hora, ponto, tipo de fala, tempo, tentativas e erro."""
    kind = re.search(r"Tipo de fala: (\w+)", call.get("input", ""))
    parts = [call.get("call_point", "?")]
    if kind:
        parts.append(kind.group(1))
    parts.append(f"{call.get('latency_ms', 0) / 1000:.1f} s")
    if call.get("attempts", 1) > 1:
        parts.append(f"{call['attempts']} tentativas")
    if call.get("error"):
        parts.append("ERRO")
    return " · ".join(parts)


def pretty(output: str | None) -> str:
    if not output:
        return "(sem resposta)"
    try:
        return json.dumps(json.loads(output), ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        return output


class CallLogReader:
    """Lê só as chamadas novas do JSONL: começa no fim do arquivo quando a sessão abre."""

    def __init__(self, path: Path, offset: int | None = None) -> None:
        self.path = path
        self._offset = offset if offset is not None else end_of(path)

    def new_calls(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self.path.open("rb") as file:
            file.seek(self._offset)
            data = file.read()
        complete = data[: data.rfind(b"\n") + 1]
        self._offset += len(complete)
        calls = []
        for line in complete.decode("utf-8", errors="replace").splitlines():
            try:
                calls.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return calls


@dataclass(frozen=True)
class AgentNote:
    at: float
    agent: str
    text: str


class AgentNotes(logging.Handler):
    """Guarda as últimas falas `self.print` dos agentes."""

    def __init__(self, size: int = 1000) -> None:
        super().__init__(level=logging.INFO)
        self._notes: deque[AgentNote] = deque(maxlen=size)
        self._count = 0
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        found = _AGENT_LINE.search(_ANSI.sub("", str(record.msg)))
        if found and not found.group(2).startswith(_MASPY_NOISE):
            with self._lock:
                self._notes.append(AgentNote(record.created, found.group(1), found.group(2).strip()))
                self._count += 1

    def since(self, count: int) -> tuple[list[AgentNote], int]:
        """As notas depois das `count` primeiras e o novo total."""
        with self._lock:
            new = min(self._count - count, len(self._notes))
            return list(self._notes)[len(self._notes) - new:] if new > 0 else [], self._count


def install_agent_notes() -> AgentNotes:
    notes = AgentNotes()
    logger = logging.getLogger("maspy")
    if logger.getEffectiveLevel() > logging.INFO:
        logger.setLevel(logging.INFO)
    logger.addHandler(notes)
    return notes


def clock(at: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(at))
