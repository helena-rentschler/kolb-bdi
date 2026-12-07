LLM_MODEL = "qwen3:8b"

LLM_MAX_ATTEMPTS = 2
"""Tentativas por chamada quando a saída não passa no formulário ou o servidor falha."""

OLLAMA_URL = "http://localhost:11434"

OLLAMA_TIMEOUT_SECONDS = 120.0

EMBEDDING_MODEL = "bge-m3"
"""Modelo de embeddings do banco de exemplos: o mesmo no índice e na consulta (ou `qwen3-embedding:0.6b`)."""
