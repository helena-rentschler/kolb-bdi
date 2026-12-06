"""Registro das chamadas ao LLM em JSONL, uma linha por chamada."""

import json
import threading
from pathlib import Path

DEFAULT_LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "llm_calls.jsonl"

# Os planos do MASPY rodam num pool de threads e podem registrar ao mesmo tempo.
_lock = threading.Lock()


def append_call(path: Path, record: dict) -> None:
    line = json.dumps(record, ensure_ascii=False)
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(line + "\n")
