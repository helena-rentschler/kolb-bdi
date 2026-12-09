# Backends de LLM

`LLM_BACKEND` (env) escolhe o backend em `llm/config.py`:

| Valor | Modelo | Uso |
|---|---|---|
| `ollama` (default) | `TUTOR_LLM_MODEL` (qwen3:8b) | Produção |
| `groq` | `GROQ_MODEL` (openai/gpt-oss-120b) | Testes rápidos |

```powershell
python -m ui.app                          # produção
$env:LLM_BACKEND="groq"; python -m ui.app # teste
```

O Groq precisa de `GROQ_API_KEY` e do pacote `openai` (`pip install openai`), que não está no `requirements.txt` porque a produção não usa. O `evaluation.run` aceita `--backend groq`.

## Limitações do Groq

- `test_case` não é validado (`sanitize_for_groq` remove do schema).
  Validação final continua com Ollama.
- TPD gratuito: 200k/dia por modelo. Trocar com `$env:GROQ_MODEL`.

## Testes de prompt isolados

Cada `tests_prompts/run_*.py` testa a versão do prompt que o agente usa hoje (as constantes `*_PROMPT_VERSION` em `agents/`), com casos fixos e o formulário real. O resultado vai para `tests_prompts/resultados_tests_prompts/` (ignorado pelo git).

```powershell
python -m tests_prompts.run_tracker --backend groq
python -m tests_prompts.run_all --backend ollama --model qwen3:14b
python -m tests_prompts.run_all --backend gemini --only tracker,lacuna
```

Cobertos: Tracker (L3), juiz de cumprimento (L4), reforços (L5), lacuna (L6) e escolha do facilitador livre (L7). Os Facilitators (L8) e o juiz de revelação (L8J) ainda não têm teste isolado.
