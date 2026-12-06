"""Leitura dos dados mockados em data/<assunto>/ (grafo e árvore escritos à mão)."""
import json
from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_mock(subject: str, name: str) -> dict[str, Any]:
    """Ex.: load_mock("bubble_sort", "knowledge_graph")."""
    path = DATA_DIR / subject / f"{name}.json"
    with path.open(encoding="utf-8") as file:
        return json.load(file)
