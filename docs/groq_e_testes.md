# Backends de LLM

`LLM_BACKEND` (env) escolhe o backend em `llm/config.py`:

| Valor | Modelo | Uso |
|---|---|---|
| `ollama` (default) | qwen3:8b | Produção |
| `groq` | gpt-oss-120b | Testes rápidos |

```powershell
python -m ui.app                          # produção
$env:LLM_BACKEND="groq"; python -m ui.app # teste
```

## Limitações do Groq

- `test_case` não é validado (`sanitize_for_groq` remove do schema).
  Validação final continua com Ollama.
- TPD gratuito: 200k/dia por modelo. Trocar com `$env:GROQ_MODEL`.

## Testes de prompt isolados

```powershell
python -m tests_prompts.run_tracker --backend groq
python -m tests_prompts.run_all --backend ollama
```

## Protótipo frações-only

`subject` é fixo em `TutorSession`; só existe `data/fracoes/`.
L1 (grafo a partir de `learning_intent`) não implementado.