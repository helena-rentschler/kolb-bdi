# kolb-bdi

Tutor multiagente BDI (MASPY) que guia o aluno pelo ciclo de aprendizagem de Kolb. Os agentes decidem; o LLM interpreta, julga e redige as falas. A interface do aluno é feita em NiceGUI.

O LLM pode rodar de dois jeitos:

| Backend | Onde roda | Quando usar |
|---|---|---|
| `ollama` (padrão) | Na sua máquina | Uso normal do tutor |
| `groq` | Na nuvem (API do Groq) | Testes rápidos, máquina sem GPU |

## Requisitos

- Python 3.12 (é a versão testada)
- Git
- **Só no modo local:** [Ollama](https://ollama.com/download) e uns 6 GB livres para o modelo `qwen3:8b`
- **Só no modo Groq:** uma chave de API do Groq (gratuita em <https://console.groq.com/keys>)

## Instalação

```powershell
git clone https://github.com/helena-rentschler/kolb-bdi.git
cd kolb-bdi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

No Linux/macOS, ative a venv com `source .venv/bin/activate`.

## Rodar com LLM local (Ollama)

1. Instale o Ollama e deixe ele aberto (o servidor fica em `http://localhost:11434`).
2. Baixe o modelo:

   ```powershell
   ollama pull qwen3:8b
   ```

3. Suba o tutor:

   ```powershell
   python -m ui.app
   ```

O navegador abre em <http://127.0.0.1:8080>. A primeira resposta demora mais porque o Ollama carrega o modelo na memória.

Para trocar de modelo sem mexer no código:

```powershell
ollama pull qwen3:14b
$env:TUTOR_LLM_MODEL="qwen3:14b"; python -m ui.app
```

## Rodar com Groq

1. Instale o pacote `openai` (o cliente do Groq usa a API compatível com OpenAI; ele não está no `requirements.txt` porque o modo local não precisa):

   ```powershell
   pip install openai
   ```

2. Defina a chave e o backend, e suba o tutor:

   ```powershell
   $env:GROQ_API_KEY="sua-chave-aqui"
   $env:LLM_BACKEND="groq"
   python -m ui.app
   ```

No Linux/macOS: `export GROQ_API_KEY=...` e `export LLM_BACKEND=groq`.

O modelo padrão é `openai/gpt-oss-120b`. Para trocar: `$env:GROQ_MODEL="outro-modelo"`.

Limitações do Groq:

- O exemplo proposto pelo facilitador (`test_case`) não é gerado nem validado, porque o Groq não aceita esse campo no schema. A fala continua sendo gerada.
- O plano gratuito tem limite de 200 mil tokens por dia por modelo. Se estourar, troque o `GROQ_MODEL`.

Detalhes em [docs/groq_e_testes.md](docs/groq_e_testes.md).

## Opções da interface

```powershell
python -m ui.app --port 8081 --no-browser
```

| Flag / variável | Efeito |
|---|---|
| `--port N` | Porta da interface (padrão 8080) |
| `--no-browser` | Não abre o navegador sozinho |
| `TUTOR_LLM_MODEL` | Modelo do Ollama (padrão `qwen3:8b`) |
| `TUTOR_OLLAMA_TIMEOUT` | Segundos de espera por chamada ao Ollama (padrão 120) |
| `TUTOR_RESPONSE_TIMEOUT` | Segundos até a interface avisar que o tutor está demorando (padrão 90) |
| `TUTOR_LLM_THINK=1` | Pede o raciocínio do modelo em toda chamada (mais lento) |
| `TUTOR_LLM_SUBJECT=1` | O LLM monta o grafo e a árvore de objetivos a partir da intenção do aluno, em vez de usar `data/fracoes/` |

Com o tutor rodando, a página <http://127.0.0.1:8080/debug> mostra as chamadas ao LLM e o que cada agente fez. As chamadas também ficam gravadas em `logs/`.

## Testes

```powershell
pytest
```

Os testes usam um LLM falso (`FakeLLM`) e não precisam de Ollama nem de Groq.

Testes de prompt isolados (usam LLM de verdade, resultado em `tests_prompts/resultados_tests_prompts/`):

```powershell
python -m tests_prompts.run_all --backend ollama
python -m tests_prompts.run_all --backend groq
```

## Sessão simulada

Um aluno simulado conversa com o tutor e sai um relatório em `logs/runs/`:

```powershell
python -m evaluation.run --misconception "acha que 1/4 é maior que 1/2 porque 4 é maior que 2"
python -m evaluation.run --backend groq --misconception "acha que 1/4 é maior que 1/2 porque 4 é maior que 2"
```

## Estrutura

| Pasta | Conteúdo |
|---|---|
| `agents/` | Agentes BDI (Orchestrator, Tracker, Communicator, Facilitators) |
| `cognitive_environment/` | Ambiente MASPY: grafo de conhecimento, árvore de objetivos, mensagens |
| `llm/` | Clientes de LLM (Ollama, Groq, Fake), prompts e formulários |
| `ui/` | Interface NiceGUI |
| `data/` | Assunto pronto (`fracoes`) e bancos de exemplos |
| `evaluation/` | Sessão simulada com aluno artificial |
| `docs/` | Arquitetura, glossário e descrição do tutor |
