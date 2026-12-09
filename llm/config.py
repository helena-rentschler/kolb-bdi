import os
from pathlib import Path

LLM_BACKEND = os.environ.get("LLM_BACKEND", "ollama")
"""'ollama' (produção) ou 'groq' (teste)."""


def make_llm(log_path: Path):
    """Cria o LLMClient conforme LLM_BACKEND. Usado pela UI e pelo evaluation.run."""
    if LLM_BACKEND == "groq":
        from .GroqClient import GroqClient
        return GroqClient(log_path=log_path, model="openai/gpt-oss-120b")
    from .OllamaClient import OllamaClient
    return OllamaClient(model=LLM_MODEL, log_path=log_path)

LLM_MODEL = "qwen3:8b"

LLM_MAX_ATTEMPTS = 2
"""Tentativas por chamada quando a saída não passa no formulário ou o servidor falha."""

OLLAMA_URL = "http://localhost:11434"

OLLAMA_TIMEOUT_SECONDS = 120.0

SIMILARITY_MAX = 0.6
"""Acima desta similaridade (Jaccard de palavras) com uma intervenção recente, a fala é repetição."""

RECENT_INTERVENTIONS = 3
"""Quantas das últimas falas do tutor entram no pedido para a conferência de repetição."""

EMBEDDING_MODEL = "bge-m3"
"""Modelo de embeddings do banco de exemplos: o mesmo no índice e na consulta (ou `qwen3-embedding:0.6b`)."""

LLM_BACKEND = os.environ.get("LLM_BACKEND", "ollama")
"""'ollama' (produção) ou 'groq' (teste)."""