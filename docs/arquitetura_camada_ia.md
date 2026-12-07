# Arquitetura da camada de IA

Este documento descreve a parte do tutor que usa modelos de linguagem: onde eles entram, o que recebem e devolvem, como os números do modelo do aluno são calculados, o uso de RAG e ferramentas, e como tudo isso se encaixa nos agentes MASPY. A visão geral do tutor está em `descricao_do_tutor.md`, e os termos em **negrito** são definidos em `GLOSSARY.md`, ambos nesta pasta. O fluxo completo está no diagrama de atividades do Lucid ("Kolb-MAS-BDI", página Atividade).

## Princípio: o BDI decide, o LLM interpreta, julga e redige

O LLM nunca escolhe a próxima fase de Kolb, o próximo objetivo ou o momento de decompor. Essas escolhas são feitas pelos planos do Orchestrator. O modelo tem três papéis: **interpretar** a mensagem do aluno, **julgar** se uma **Evidência** cumpre um objetivo e **redigir** a intervenção que o aluno lê. O julgamento de cumprimento é a única definição de **Objetivo cumprido**, e ele não olha para o grafo.

O LLM sempre devolve um formulário validado por JSON Schema, nunca texto livre para o código interpretar. Os números do modelo do aluno (**Domínio**, **Confiança** e **Relevância para o objetivo**) são calculados pelo código a partir dessas respostas.

Cada chamada é montada do zero a partir do estado do ambiente: o objetivo atual, os conceitos e relações, os equívocos do aluno e as últimas mensagens. Não há uma conversa longa e livre com o modelo. Reinjetar as regras a cada turno combate a deriva de alinhamento ao longo da sessão, e julgar contra o objetivo explícito combate a bajulação.

O modelo é o `qwen3:8b`, servido pelo Ollama.

## Onde o LLM entra

São oito pontos de chamada, tirados do diagrama de atividades, mais o juiz curto das salvaguardas da fala (L8J):

| # | Agente | Nó do diagrama | O que o LLM faz | Saída |
|---|---|---|---|---|
| L1 | Tracker | `start knowledge graph` | Monta o grafo de conhecimento a partir da intenção do aluno | grafo |
| L2 | Orchestrator | `build objective tree and select first objective (EC)` | Monta a árvore de objetivos sobre o grafo | árvore |
| L3 | Tracker | `invoke LLM` | Interpreta a mensagem: tipo, conceitos e relações tocados, equívocos, sinais de carga e de reflexão | formulário do Tracker |
| L4 | Orchestrator | `invoke LLM and analyse if evidence fulfills current objective` | Julga se a evidência cumpre o **Objetivo atual** | sim/não + trecho |
| L5 | Orchestrator | `invoke LLM and analyse if evidence fulfills 4 subobjectives` | Julga quais **Subobjetivos de reforço** a evidência cumpre | ids + trechos |
| L6 | Orchestrator | `create 1 to 4 reinforcement subobjectives` | Escolhe as fases de que a **Lacuna** precisa; a primeira é sempre a EC | fases |
| L7 | Orchestrator | `invoke llm and choose facilitator based on message only` | Para uma mensagem que não é resposta, escolhe o facilitador | fase de Kolb |
| L8 | Facilitator | `formulate answer` | Redige a intervenção | texto + metadados |
| L8J | Facilitator | `judge answer leak` | Juiz curto das salvaguardas: a fala entrega a resposta? | `reveals_answer` + trecho |

Por enquanto, o grafo e a árvore de frações são escritos à mão e carregados de arquivos, então L1 e L2 ainda não são chamados. A interpretação (L3) e o julgamento (L4) ficam em chamadas separadas: interpretar é papel do Tracker, e decidir se um objetivo foi cumprido é gestão de objetivos, papel do Orchestrator.

Não usam LLM, porque são cálculo do código: a relevância, a lacuna, os contadores de **Insistência** e de mensagens fora do assunto, a atualização de domínio e confiança, e o encaminhamento de mensagens feito pelo Communicator.

```mermaid
flowchart LR
    A[Aluno] -->|mensagem| C[Communicator]
    C -->|messages / learning_intent| Env[(Ambiente cognitivo)]
    Env -->|percepções| T[Tracker]
    T -- L1, L3 --> LLM[(Ollama local)]
    T -->|Evidence, Misconception, mastery, confidence| Env
    Env -->|percepções| O[Orchestrator]
    O -- L2, L4 a L7 --> LLM
    O -->|compose Goal| F[Facilitator da fase]
    F -- L8 --> LLM
    F --> C
    C -->|resposta| A
```

## Contratos

Os formulários abaixo são esboços. O código monta o JSON Schema a cada turno, transformando os ids possíveis em `enum`, para que o modelo não consiga inventar um id. Toda afirmação sobre o aluno vem com o trecho literal da mensagem que a sustenta, e o código recusa trechos que não existem nela.

### Interpretação da mensagem (L3)

```python
class MisconceptionHit(BaseModel):
    misconception_id: str            # id de um Equívoco ATIVO deste aluno, ou "new"
    description: str                 # obrigatório quando "new"
    concept_ids: list[ConceptId]     # enum: ids do grafo
    relation_ids: list[RelationId]   # enum: ids do grafo
    quote: str                       # trecho literal da mensagem

class TrackerOutput(BaseModel):
    message_type: MessageType        # Question | Answer | Request_example | Request_help
    concept_ids: list[ConceptId]     # conceitos que a mensagem menciona ou usa
    relation_ids: list[RelationId]   # relações que a mensagem menciona ou usa
    misconceptions: list[MisconceptionHit]
    load_signals: LoadChecklist      # checklist de carga cognitiva
    reflection_signals: ReflectionChecklist
```

Não há catálogo de equívocos: o Tracker compara a mensagem com os **Equívocos** ativos do próprio aluno e, se o erro for novo, devolve `"new"` com a descrição e os conceitos e relações envolvidos. O Tracker também não diz se a mensagem cumpre o objetivo; isso é decidido em L4.

### Cumprimento (L4 e L5)

```python
class FulfilmentOutput(BaseModel):
    fulfilled: bool
    quote: str                       # trecho que sustenta o julgamento

class ReinforcementFulfilmentOutput(BaseModel):
    fulfilled_ids: list[ObjectiveId] # enum: Subobjetivos de reforço ainda abertos
    quotes: dict[ObjectiveId, str]
```

O erro mais caro é o falso "cumpriu", que deixa o aluno avançar sem ter entendido; na dúvida, o prompt deve preferir `false`. Quando L5 encerra todos os subobjetivos de reforço que faltavam, a lacuna fecha e o tutor volta ao objetivo pai.

### Pedido ao Facilitator (`compose`)

Todos os ramos de decisão do Orchestrator terminam num pedido de redação ao Facilitator da fase atual:

| Campo | Conteúdo |
|---|---|
| `kind` | `new_objective`, `insist` (**Insistência**), `reorient` (**Reorientação**), `confirm` (pergunta de confirmação, quando a lacuna está vazia), `clarify` (**Subobjetivo de esclarecimento**), `relieve_load` (**Subobjetivo de alívio de carga**), `reinforce` (**Subobjetivo de reforço**), `skipped` (depois de um **Objetivo pulado**) ou `free` (mensagem sem objetivo, L7) |
| `phase` | a **Fase de Kolb** do objetivo atual |
| `objective` | descrição e conceitos e relações do objetivo atual |
| `focus` | o equívoco ou a lacuna em foco, quando houver |
| `history` | últimas mensagens e intervenções, para evitar repetição |

Os valores de `kind` correspondem aos ramos do diagrama; se surgir um ramo novo, o conjunto cresce junto. Há um Facilitator por Fase de Kolb, cada um com seu próprio prompt.

## Números calculados pelo código

### Domínio e confiança

Os dois vão de 0 a 1 e começam em 0 para todo conceito e toda relação.

O domínio muda em dois eventos. Quando um objetivo é cumprido (L4 ou L5), o Orchestrator aplica `mastery += α × (1 − mastery)` aos conceitos e relações do objetivo; cumprir um subobjetivo de esclarecimento recupera o domínio por essa mesma regra. Quando um equívoco é detectado, novo ou reaparecendo, o Tracker aplica `mastery −= β × mastery` aos conceitos e relações do equívoco. Só mencionar um conceito não muda o domínio.

A confiança sobe a cada evidência sobre o conceito, seja ele citado pelo Tracker com trecho validado, envolvido num equívoco ou parte de um objetivo cumprido: `confidence += γ × (1 − confidence)`. Ela nunca desce. Com γ = 0,3, um conceito passa de `confidence_min` (0,6) na terceira evidência. É a única confiança do modelo.

O Tracker roda L3 uma vez por mensagem. Rodar três vezes e usar a concordância entre as rodadas como confiança foi descartado por enquanto: num teste, as rodadas concordaram até nos erros, e o custo triplicava. Isso fica como experimento para quando houver um conjunto rotulado que permita medir se a concordância indica acerto. A limitação aceita da regra atual é que um crédito indevido do Tracker sobe a confiança tanto quanto um acerto.

A confiança aparece em três lugares: na formação da lacuna, que só considera conceitos com confiança suficiente; no peso da relevância; e na pergunta de confirmação que o tutor faz quando a lacuna está vazia.

### Relevância para o objetivo

Sendo E os conceitos e relações da evidência (ou do equívoco) e O os do objetivo atual:

```text
peso(i)    = importance(i) × (1 − mastery(i)) × (0,5 + 0,5 × confidence(i))
relevância = Σ peso(i) para i em E ∩ O  ÷  Σ peso(i) para i em E
```

Abaixo de `relevance_limiar`, a mensagem conta como **Fora do assunto**. Uma mensagem sem nenhum alvo tem relevância zero.

### Constantes

São sugestões iniciais, a calibrar com o uso. Estão também no diagrama e no módulo de constantes do código.

| Constante | Valor | Papel |
|---|---|---|
| `relevance_limiar` | 0,5 | Relevância mínima para a mensagem contar como no assunto |
| `relevance_confidence_floor` | 0,5 | Peso mínimo de um conceito com confiança 0 |
| `confidence_min` | 0,6 | Confiança mínima para um conceito entrar na lacuna |
| `offtopic_n` | 2 | Mensagens fora do assunto seguidas antes de decompor |
| `insistance_threshold` | 2 | Tentativas no assunto, na mesma fase, antes de decompor |
| `cognitive_load_limiar` | 0,6 | Dispara o subobjetivo de alívio de carga |
| `operation_depth` / `max_depth` | 3 / 4 | Profundidade normal e máxima da árvore |
| `llm_rounds` | 1 | Interpretações por mensagem (3 só no experimento de concordância) |
| `mastery_alpha` (α) | 0,3 | Subida do domínio por objetivo cumprido |
| `mastery_beta` (β) | 0,3 | Queda do domínio por equívoco |
| `confidence_gamma` (γ) | 0,3 | Subida da confiança por evidência |

## Modelos locais

A máquina de referência tem uma RTX 3060 de 12 GB, 16 GB de RAM e um Ryzen 5 3600.

| Papel | Recomendação | VRAM aprox. | Alternativas |
|---|---|---|---|
| LLM principal | Qwen3-8B (Q4_K_M) | ~5,5 GB + KV cache | Gemma 3 12B (QAT), Qwen3-14B Q4 |
| Embeddings | bge-m3 ou qwen3-embedding:0.6b | ~0,6 a 1,2 GB | nomic-embed-text (fraco em português) |
| Máquinas sem GPU | Qwen3-4B Q4 | CPU/RAM | — |

O Qwen3-8B tem bom desempenho socrático na literatura, bom português, *tool calling* e saída estruturada no Ollama, permite ligar ou desligar o raciocínio por chamada e cabe em 12 GB junto com o modelo de embeddings. Como a escolha final depende da avaliação, o modelo é só configuração. O servidor fica atrás de uma interface `LLMClient`, para que trocar de servidor não afete o resto, e um `FakeLLM` com respostas prontas permite testar os planos sem o modelo real.

## Conhecimento e RAG

O RAG serve para dar ao LLM material confiável e fechado, não para trazer teoria.

| Uso | Conteúdo | Quem usa |
|---|---|---|
| Grafo do assunto | conceitos e relações, com importância | Tracker (L1) |
| Exemplos de intervenção (*few-shot*) | boas intervenções por fase e por `kind` | Facilitator (L8) |

O objetivo atual não é RAG: ele é lido diretamente do ambiente. O conteúdo de frações fica versionado no repositório. Como o corpus é pequeno, uma busca híbrida (BM25 + densa) em memória basta, desde que índice e consulta usem o mesmo modelo de embeddings.

## Ferramentas e salvaguardas

| Ferramenta | Quem chama | Como |
|---|---|---|
| `check_test_case(input, property)` | Facilitator, via *tool calling*, e as salvaguardas | Confere se o exemplo que o LLM propõe ao aluno tem a propriedade afirmada (por exemplo, que 2/4 e 1/2 são equivalentes ou que 2/3 é maior que 3/5). É genérica: cada assunto define as propriedades que sabe verificar, e a verificação é uma conta simples, não execução de código. |

O tutor é feito para conceitos de ensino fundamental e, no máximo, médio. Ele não executa código enviado pelo aluno: toda evidência sobre o aluno vem do texto da mensagem, interpretado pelo Tracker. A única ferramenta serve para o tutor não propor um exemplo errado.

A fala do Facilitator passa por três salvaguardas. Ela não pode entregar a resposta pronta, o que é verificado por regra (por exemplo, a resposta final ou a regra escrita por extenso) e depois por um juiz LLM curto; se reprovar, a fala é gerada de novo uma vez e, se falhar de novo, usa-se um exemplo do banco. Ela precisa corresponder ao `kind` e à fase pedidos, que vêm repetidos na saída e são conferidos pelo código. E ela não pode repetir intervenções recentes, que vão no prompt e são comparadas por similaridade.

## Integração com o MASPY

Os agentes são BDI, e as chamadas ao LLM acontecem dentro de planos. Algumas características do MASPY importam aqui:

- Planos síncronos rodam num pool de threads, então uma chamada de 5 a 12 segundos ao LLM não trava o ciclo do agente.
- Cada agente pode ter várias intenções em paralelo. Para o Tracker e o Facilitator, é preciso evitar que duas mensagens próximas escrevam no ambiente ao mesmo tempo, limitando as intenções ou tornando o processamento idempotente pelo id da mensagem.
- Valores de crenças, objetivos e percepções precisam ser hasháveis.
- As percepções do ambiente viram crenças dos agentes automaticamente, com o nome do ambiente como fonte. Elas são usadas diretamente no contexto dos planos e não devem ser copiadas para crenças próprias.
- As decisões do diagrama viram planos alternativos para o mesmo gatilho, diferenciados pelo contexto. Uma ação no ambiente que não pode ser feita levanta `ActionFailed`, tratada por um plano de falha.

Uma referência útil é a integração de um colega ([VictorNovoli/Artigo](https://github.com/VictorNovoli/Artigo), `smallm.py`). Vale reaproveitar a ideia de chamar o LLM dentro de um plano, de tratar a resposta do modelo como sugestão e de ter um caminho explícito para quando o modelo falha. O que muda aqui é usar formulários com ids fechados em vez de texto livre, um serviço de LLM substituível nos testes em vez de chamadas dentro do arquivo do agente, e eventos do ambiente em vez de esperas com `sleep`.

### Um turno

```mermaid
sequenceDiagram
    participant Al as Aluno
    participant Co as Communicator
    participant Env as Ambiente
    participant Tr as Tracker
    participant Or as Orchestrator
    participant Fa as Facilitator da fase
    Al->>Co: mensagem
    Co->>Env: registra a mensagem
    alt sessão ainda sem intenção
        Co->>Env: learning_intent
        Env-->>Tr: percepção
        Tr->>Env: grafo (L1)
        Env-->>Or: percepção do grafo pronto
        Or->>Env: árvore (L2) e primeiro objetivo, da fase EC
    else sessão em andamento
        Co->>Tr: interpret_message
        Tr->>Tr: L3
        Tr->>Env: Evidence, Misconception, domínio, confiança, perfis
        Env-->>Or: percepções
        Or->>Or: L4 a L7, relevância, contadores, lacuna
    end
    Or->>Fa: compose (kind, phase, objective, focus)
    Fa->>Fa: L8 e salvaguardas
    Fa->>Co: texto
    Co->>Al: resposta
```

O ambiente já oferece o que esse fluxo precisa: a intenção de aprendizagem, o pedido para encerrar, o objetivo atual, os contadores, os estados e tipos de objetivo, e as ações para registrar evidências e equívocos, cumprir e pular objetivos e navegar pelas fases. Os objetivos têm identificadores, que os formulários de L5 exigem.

## Avaliação

| Camada | Dados | Métrica |
|---|---|---|
| Interpretação (L3) | 50 a 100 mensagens sobre frações rotuladas por duas pessoas: tipo, conceitos e relações tocados, equívocos, itens dos checklists | acurácia por campo, F1 de conceitos e de equívocos, κ por item |
| Cumprimento (L4) | as mesmas mensagens, com "cumpre o objetivo X?" | acurácia e taxa de falso "cumpriu" |
| Facilitator (L8) | cerca de 30 pedidos `compose`, cobrindo todos os `kind` | vazamento de resposta, aderência a `kind` e fase, pertinência |
| Ponta a ponta | um aluno simulado por LLM, com um equívoco plantado | turnos até o equívoco ser resolvido e até um objetivo ser cumprido |

O aluno simulado (`evaluation/`) recebe o assunto, o equívoco plantado e um estilo (confiante e errado, inseguro ou fora do assunto). A primeira fala é a intenção de aprendizagem; as seguintes vêm do LLM, num ponto de chamada próprio (`SIM`), fora dos oito do tutor. A sessão roda contra os agentes até um limite de turnos e mede os turnos até um equívoco do aluno deixar de estar ativo e até um objetivo da árvore inicial ser cumprido. `python -m evaluation.run --misconception "..."` usa o modelo do Ollama e grava, em `logs/runs/`, o log da execução e o relatório (`report.md` e `report.json`), montado a partir desse log.

Toda chamada ao LLM é registrada em JSONL: id da mensagem, ponto de chamada, versão do prompt, modelo, entrada, saída, latência e número de tentativas.

## O que já se aprendeu com o modelo

Um teste com o `qwen3:8b`, ainda no desenho anterior (com critérios e catálogo de equívocos), deixou lições que continuam valendo. A saída estruturada com ids fechados funciona: todos os JSONs saíram válidos, e o modelo não cedeu ao "meu professor disse". O schema precisa forçar todos os campos, porque o modelo omitia itens de lista, e precisa aceitar vários equívocos por mensagem. Carga cognitiva foi o campo mais fraco, porque o modelo confunde estar errado com estar confuso; daí a abordagem por checklist descrita em `prompts_agentes.md`. Exigir o trecho literal, validado pelo código, reduz crédito ou culpa sem menção explícita. Com o raciocínio ligado, o modelo acerta mais os casos difíceis, mas inventa evidência e leva cerca de 2,5 vezes mais tempo; a escolha depende da avaliação no conjunto rotulado.

## Próximos passos

1. Trazer para a base atual o `LLMClient` com o Ollama, a saída estruturada com Pydantic e o `FakeLLM`, para testar os planos sem o modelo real.
2. Completar o conteúdo de frações com os exemplos de intervenção.
3. Implementar a interpretação no Tracker (L3) e montar o conjunto rotulado.
4. Implementar os julgamentos do Orchestrator (L4 a L7).
5. Implementar os Facilitators (L8), com salvaguardas e `check_test_case`.
6. Construir o aluno simulado e as métricas de ponta a ponta.

Os passos 1 a 4 já permitem rodar um turno completo.
