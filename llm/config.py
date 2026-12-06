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
