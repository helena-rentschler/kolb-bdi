# Mudanças da branch `feat/test`

Esta branch traz para a `main` o que foi ajustado nos testes com o LLM local (qwen3, branch `teste/KAN-32-com-llm`). A base é a `main` de `434688f` (PRs KAN-25/28/30/31/32). Onde as duas versões divergiam, o Orchestrator da `main` foi a base, e as mudanças dos testes foram portadas para cima dele. Suíte: 400 testes passando.

## 1. Assunto livre gerado pelo LLM (L1, L2)

- Com `TUTOR_LLM_SUBJECT=1`, o grafo de conhecimento (L1, `prompts/knowledge_graph_v1.md`) e a árvore de objetivos (L2, `prompts/objective_tree_v5.md`) saem do LLM a partir da intenção do aluno. Sem a flag, vale o assunto escrito à mão (frações).
- A árvore gerada passa por validadores em `llm/forms.py` (`ObjectiveTreeOutput`, `ObjectiveSpec`). Eles recusam, por exemplo, objetivos que dependem de sala de aula, que pedem para "dizer qual" ou que só mandam descrever, e títulos longos.
- Se a geração falha, o aluno é avisado e reescreve o assunto. Isso acontece em `objective_tree_failed`, `no_first_objective` e `restart_subject` (`agents/Orchestrator.py`), junto com `restartSubject` (`cognitive_environment/CognitiveEnvironment.py`).
- Outras flags em `llm/config.py`: `TUTOR_LLM_MODEL`, `TUTOR_OLLAMA_TIMEOUT` e `TUTOR_LLM_THINK`.

## 2. Tracker (L3)

- O prompt passou para a v3 (`prompts/tracker_v3.md`), com os itens c1–c6 de carga e r1–r6 de reflexão.
- Uma dúvida clara (item c1: "não entendi", "o que é numerador?") eleva a carga para pelo menos `DOUBT_LOAD = 0.8`. Isso fica acima de `COGNITIVE_LOAD_LIMIAR` e dispara o alívio de carga, em que o CA explica de forma simples (`cognitive_load(..., doubt=)` em `cognitive_environment/assessment.py`).
- A carga é registrada antes da evidência, para o Orchestrator decidir já com a carga desta mensagem.
- Equívocos são registrados em respostas e em perguntas, mas não em pedidos de exemplo ou de ajuda (veja a seção "Para revisar", item 4).

## 3. Facilitators (L8, L8J)

- A fala sai em partes (`SpeechParts` em `llm/forms.py`): reconhecimento, situação e pergunta, mais um campo de pista quando é `relieve_load`. Ela tem no máximo 3 frases, e perguntas de sim/não são reabertas.
- O juiz de revelação (L8J, `prompts/facilitator_judge_v4.md`) recusa a fala que entrega a resposta. Na fase CA, explicar não conta como revelar.
- O prompt recebe pares de pergunta ruim → boa (`llm/QuestionPairs.py`, `data/exemplos/perguntas.json`). Se o LLM falha, a fala vem do banco de exemplos (`data/exemplos/intervencoes_neutras.json`), e o tutor não fica mudo.
- Os prompts estão na v7 (`prompts/facilitator_{ec,or,ca,ea}_v7.md`):
  - **CA:** ensina do jeito tradicional, com ligação entre experiência e teoria, co-construção, contraste com o equívoco e organização do conteúdo. Não exige que o aluno já saiba.
  - **EC:** ativa a intuição sem usar os termos que o aluno ainda vai aprender.

## 4. Orchestrator: fluxo quando a resposta não cumpre o objetivo

O fluxo segue o diagrama de atividade do Lucid ("Kolb-MAS-BDI", página Atividade). A decisão é guardada na crença `failure_response` (`note_failure_response` em `agents/Orchestrator.py`).

| Situação | Resposta |
| --- | --- |
| No assunto, 1ª tentativa | insistir (`insist`) |
| No assunto, 2ª tentativa (`INSISTANCE_THRESHOLD`) | pista dada pelo **CA**, em qualquer fase (`request_hint`) |
| No assunto, 3ª tentativa (`MAX_ATTEMPTS_PER_OBJECTIVE`) | decompor pela lacuna da mensagem (L6, depois reforços julgados pelo L5) |
| Resposta certa mas incompleta | aprofundar no que falta (`deepen`, `request_focused_speech`) |
| Fora do assunto | reorientar; na 2ª seguida (`OFFTOPIC_N`), decompor pela lacuna do objetivo |
| Lacuna vazia | pergunta de confirmação na mesma fase, uma vez por objetivo |
| Já decomposto, subobjetivo ou já confirmado | pular o objetivo e ir para a próxima fase |

Também mudaram:
- Pedido de ajuda com um objetivo em andamento gera uma pista do CA, e não uma fala livre (`route_message`).
- Depois de um acerto, a fala seguinte confirma o que foi alcançado (`just_achieved`, `request_speech_after_achievement`).
- Quando a trilha acaba, o tutor diz isso (`TRAIL_DONE`). O ambiente sobe para o próximo ramo antes.
- O juiz L4 recebe o objetivo em forma cobrável (`what_to_show`). Num esclarecimento, ele cobra a ideia certa, não a descrição do equívoco.

## 5. Interface

- Trilha de objetivos em grafo, com os subobjetivos expandidos (`ui/trail.py`).
- Página `/debug`: um quadro por agente com as chamadas ao LLM e os avisos do código (`ui/debug_page.py`, `ui/trace.py`).
- Cada sessão é gravada em `logs/sessoes/<início>/` (`ui/recorder.py`): `eventos.jsonl`, `chat.md` e `sessao.json`.
- O aluno fica à direita e o tutor mostra o tempo de resposta (`docs/spec_frontend.md` atualizado).

## Para revisar: comportamentos da `main` que mudaram

Testes da `main` foram ajustados para refletir estes pontos, de propósito:

1. **A decomposição vem na 3ª tentativa, não na 2ª.** Antes vêm insistir e a pista do CA.
   - Código: `note_failure_response`, `decompose_on_lacuna` (`agents/Orchestrator.py`) e `MAX_ATTEMPTS_PER_OBJECTIVE` (`cognitive_environment/constants.py`).
   - Testes: `tests/test_orchestrator_decomposition.py` e `tests/test_orchestrator_reinforcement.py`, que passam a ter uma fala a mais antes dos reforços.
2. **L6 sem fases válidas pula o objetivo.** Na `main`, o tutor continuava insistindo.
   - Código: `decomposition_not_made` (`agents/Orchestrator.py`).
   - Teste: `tests/test_orchestrator_attempts.py`.
3. **Desvio cumprido julga também a origem.** Quando a resposta cumpre um esclarecimento ou alívio de carga, o mesmo L4 julga o objetivo de origem; se cumpriu, o tutor avança sem repetir a pergunta. Custa uma chamada L4 a mais.
   - Código: `close_fulfilled_objective`, `judge_origin` e `DETOUR_KINDS` (`agents/Orchestrator.py`).
   - Testes: `tests/test_orchestrator_load_relief.py`, `tests/test_orchestrator_clarification.py` e `tests/test_evaluation_session.py` (L4 de 2 para 3 chamadas).
4. **Equívoco em resposta e pergunta, não em pedido.** A `main` registrava equívoco em qualquer mensagem. Agora pedidos de exemplo ou de ajuda são ignorados: na sessão real, "pode explicar com um exemplo? tipo 10% de 100" virava equívoco. Uma pergunta com ideia errada ainda é esclarecida.
   - Código: `ignore_misconception_in_example_request` e `ignore_misconception_in_help_request` (`agents/Tracker.py`).
   - Testes: `tests/test_Tracker.py` e `tests/test_orchestrator_clarification.py`.
5. **Juiz L4 sem saída válida leva o tutor a insistir.** Antes, o tutor ficava mudo.
   - Código: `answer_not_judged` (`agents/Orchestrator.py`).
   - Teste: o de "tutor não respondeu", em `tests/test_evaluation_session.py`, simula o silêncio com uma pergunta sem L7.

Além disso, a `main` chamava o prompt do L5 sem que o arquivo existisse. Ele foi criado: `prompts/reinforcement_fulfilment_v1.md`.

**Não coberto pelos testes:** os testes usam um LLM falso. Os itens 1 e 3 ainda precisam ser vistos numa sessão com o qwen3.

## Depois do merge da PR #25 (2026-12-09)

- **Backend Groq e testes de prompt** (PR #25): `LLM_BACKEND=groq` e `tests_prompts/` (ver `docs/groq_e_testes.md`).
- **L6 na v2** (`prompts/lacuna_phases_v2.md`): escolhe as fases pelo tipo de lacuna, em vez de quase sempre as 4.
- **Reforço sem cumprir segue o diagrama:** sem reforço cumprido, insiste até `INSISTANCE_THRESHOLD`; depois, o reforço é pulado e a sessão vai para o próximo, ou volta ao pai (`continue_reinforcements`). Antes repetia o mesmo reforço sem fim.
- **Fora do assunto sem como decompor:** o objetivo é pulado, como no diagrama, em vez de reorientar sem fim (`note_failure_response`).
- Diagrama ("Atividade") atualizado: aprofundar (`deepen`), desvio cumprido julga a origem, conferência da fala no Facilitator (regras + L8J) e escolha L4/L5 pelo tipo do objetivo.

## Melhorias futuras

1. **Rever equívocos antigos quando o objetivo muda.** O diagrama manda, depois de "Update Current Objective", conferir os equívocos ativos e abrir esclarecimento se forem relevantes para o novo objetivo ("Check Old Misconceptions"). O código só olha o equívoco da mensagem atual (`clarifiable_misconception` exige `m.messages[-1].id == message_id`).
