import os
from pathlib import Path

LLM_MODEL = os.environ.get("TUTOR_LLM_MODEL", "qwen3:8b")
"""Modelo do Ollama para L1 a L8; TUTOR_LLM_MODEL troca sem mexer no código (ex.: qwen3:14b)."""

LLM_BACKEND = os.environ.get("LLM_BACKEND", "ollama")
"""'ollama' (produção) ou 'groq' (teste rápido; precisa de GROQ_API_KEY e do pacote openai)."""

GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
"""Modelo do Groq quando LLM_BACKEND=groq."""


def make_llm(log_path: Path):
    """Cria o LLMClient conforme LLM_BACKEND. Usado pela UI e pelo evaluation.run."""
    if LLM_BACKEND == "groq":
        from .GroqClient import GroqClient
        return GroqClient(log_path=log_path, model=GROQ_MODEL)
    from .OllamaClient import OllamaClient
    return OllamaClient(model=LLM_MODEL, log_path=log_path)

LLM_MAX_ATTEMPTS = 2
"""Tentativas por chamada quando a saída não passa no formulário ou o servidor falha."""

OLLAMA_URL = "http://localhost:11434"

OLLAMA_KEEP_ALIVE = "30m"
"""Quanto tempo o Ollama mantém o modelo carregado entre chamadas (o aluno pensa antes de responder)."""

OLLAMA_TIMEOUT_SECONDS = float(os.environ.get("TUTOR_OLLAMA_TIMEOUT", "120"))

SIMILARITY_MAX = 0.6
"""Acima desta similaridade (Jaccard de palavras) com uma intervenção recente, a fala é repetição."""

RECENT_INTERVENTIONS = 3
"""Quantas das últimas falas do tutor entram no pedido para a conferência de repetição."""

EMBEDDING_MODEL = "bge-m3"
"""Modelo de embeddings do banco de exemplos: o mesmo no índice e na consulta (ou `qwen3-embedding:0.6b`)."""

LLM_THINK = os.environ.get("TUTOR_LLM_THINK") == "1"
"""Pede ao modelo o raciocínio (thinking) em toda chamada; fica no log e na tela /debug. Mais lento."""

LLM_GENERATES_SUBJECT = os.environ.get("TUTOR_LLM_SUBJECT") == "1"
"""Feature flag: com TUTOR_LLM_SUBJECT=1 o LLM monta o grafo (L1) e a árvore (L2) a partir da
intenção do aluno. Desligada, os dois vêm escritos à mão de data/<assunto>/."""
