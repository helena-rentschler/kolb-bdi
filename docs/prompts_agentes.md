# Especificação dos prompts dos agentes

Esta especificação define os prompts que o tutor envia ao LLM local (`qwen3:8b`, via Ollama): o que cada um recebe, o que devolve, as regras que precisa seguir e como ele é aceito. Os termos em **negrito** estão definidos em `GLOSSARY.md`. Os pontos de chamada **L1–L8** (e o juiz L8J) são os da seção "Onde o LLM entra" de `arquitetura_camada_ia.md`, e os contratos completos dos formulários estão na seção "Contratos" do mesmo documento.

## Escopo

| Prompt | Agente | Ponto | Função |
|---|---|---|---|
| `tracker` | Tracker | L3 | Interpretar a mensagem do aluno |
| `fulfilment` | Orchestrator | L4 | Julgar se a evidência cumpre o **Objetivo atual** |
| `reinforcement_fulfilment` | Orchestrator | L5 | Julgar quais **Subobjetivos de reforço** a evidência cumpre |
| `lacuna_phases` | Orchestrator | L6 | Escolher as fases de que a **Lacuna** precisa |
| `free_facilitator` | Orchestrator | L7 | Escolher o facilitador para uma mensagem que não é resposta |
| `facilitator_ec`, `_or`, `_ca`, `_ea` | Facilitator da fase | L8 | Redigir a intervenção |
| `simulated_student` | Aluno simulado (avaliação) | SIM | Escrever a próxima mensagem do aluno, com o equívoco plantado |

O ponto SIM não faz parte do tutor: é do aluno simulado da avaliação ponta a ponta (`arquitetura_camada_ia.md`, seção "Avaliação").

L1 (grafo) e L2 (árvore) estão fora do escopo enquanto o grafo e a árvore forem carregados de arquivos. O Communicator não usa LLM.

## Requisitos gerais

Valem para todos os prompts.

- **G1. Papel do LLM.** O prompt pede ao modelo que interprete, julgue ou redija. Nunca pede a próxima fase, o próximo objetivo ou se é hora de decompor; isso é decidido pelos planos do Orchestrator.
- **G2. Saída estruturada.** A saída é um formulário validado por JSON Schema, passado ao Ollama. O prompt explica como preencher cada campo.
- **G3. Números fora do modelo.** O modelo não atribui domínio, confiança nem relevância. Responde só a perguntas concretas: sim/não, escolha numa lista, trecho da mensagem.
- **G4. Contexto montado a cada chamada.** O prompt é gerado do zero a partir do ambiente (objetivo atual, conceitos e relações, equívocos ativos do aluno, últimas mensagens), sem histórico livre de conversa com o modelo.
- **G5. Ids fechados.** Conceitos, relações, equívocos e subobjetivos aparecem com id e descrição curta, e o schema só aceita esses ids (`enum`). A única exceção é `"new"`, para um **Equívoco** que o aluno ainda não tinha. Não existe catálogo de equívocos.
- **G6. Trecho literal.** Toda afirmação sobre o aluno vem com o trecho da mensagem que a sustenta. O código rejeita trechos que não aparecem na mensagem.
- **G7. Autoridade não conta.** Os prompts `tracker`, `fulfilment` e `reinforcement_fulfilment` dizem explicitamente que apelos a autoridade ("meu professor disse") não tornam uma afirmação correta.
- **G8. Idioma.** Prompts e falas em português.
- **G9. Versionamento.** Cada prompt fica num arquivo próprio, versionado (`tracker_v1.md`, `fulfilment_v1.md`, ...), fora do código. Toda chamada registra no log a versão do prompt usada.
- **G10. Uma mudança por vez.** Uma nova versão só substitui a anterior depois de passar pela avaliação descrita em "Critérios de aceitação" sem piorar nenhum campo de forma relevante.

## `tracker` (L3)

Lê a última mensagem do aluno e registra o que ela mostra. Não julga se o objetivo foi cumprido e não sugere o que fazer.

**Entradas:** a mensagem; o objetivo atual, com seus conceitos e relações; os conceitos e relações do grafo (id e descrição); os equívocos ativos do aluno; as 2 ou 3 mensagens anteriores.

**Saída:** `TrackerOutput`.

| Campo | Requisito |
|---|---|
| `message_type` | Um de `Question`, `Answer`, `Request_example`, `Request_help`, cada um definido no prompt com dois exemplos. Uma hipótese em forma de pergunta ("será que é só somar os de cima e os de baixo?") é `Answer`. |
| `concept_ids`, `relation_ids` | Só o que a mensagem menciona ou usa. Não dar crédito por conceitos implícitos. |
| `misconceptions` | Todos os equívocos presentes, não só o principal. Cada um é o id de um equívoco ativo que reapareceu, ou `"new"` com descrição e conceitos e relações envolvidos. |
| `load_signals` | Checklist de carga cognitiva (ver "Carga e reflexão"). O prompt diz que estar errado não é sinal de carga. |
| `reflection_signals` | Checklist de profundidade de reflexão (ver "Carga e reflexão"). |

Roda uma vez por mensagem (`llm_rounds = 1`).

## `fulfilment` (L4)

**Entradas:** a descrição do objetivo atual (o que o aluno deve mostrar), a **Fase de Kolb** e a mensagem.

**Saída:** `FulfilmentOutput` = `fulfilled: bool` e `quote`.

- É a única definição de **Objetivo cumprido**; o prompt não recebe o grafo.
- Na dúvida, o prompt manda responder `false`. O falso "cumpriu" é o erro mais caro.
- O prompt traz exemplos de "cumpre" e "não cumpre" para objetivos de cada fase.

## `reinforcement_fulfilment` (L5)

**Entradas:** os subobjetivos de reforço ainda abertos (id, fase, descrição) e a mensagem.

**Saída:** `ReinforcementFulfilmentOutput` = `fulfilled_ids` e um `quote` por id.

- Uma mensagem pode cumprir vários subobjetivos.
- Os mesmos cuidados de `fulfilment` valem aqui.

## `lacuna_phases` (L6)

**Entradas:** os conceitos e relações da lacuna e a mensagem que levou à decomposição.

**Saída:** de 1 a 4 fases, sem repetição, sendo EC a primeira. O schema garante as duas restrições.

## `free_facilitator` (L7)

Usado quando `message_type` não é `Answer`.

**Entradas:** a mensagem e o assunto da sessão.

**Saída:** a Fase de Kolb mais adequada para atender ao pedido.

## `simulated_student` (SIM)

Usado só na avaliação ponta a ponta, para o aluno simulado falar com o tutor.

**Entradas:** o assunto, o equívoco plantado, o estilo (confiante e errado, inseguro ou fora do assunto) e a conversa até agora.

**Saída:** `{"text": str}`, a próxima mensagem do aluno, com no máximo duas frases curtas.

## `facilitator_<fase>` (L8)

Há um prompt por Fase de Kolb. Cada um transforma o pedido `compose` do Orchestrator numa fala curta que faz o aluno pensar sem entregar a resposta.

**Entrada:** o pedido `compose`, com `kind`, `phase`, objetivo atual, `focus` (equívoco ou lacuna) e histórico.

**Saída:** `{"text": str, "kind": str, "phase": str, "test_case": list | null}`. Cada item de `test_case` é `{"property": str, "input": {campo: valor}}`, uma afirmação sobre o exemplo proposto no formato de `check_test_case`; o código confere todas antes de a fala sair.

O juiz de F1 (L8J, `facilitator_judge`) recebe o objetivo, as relações e a fala, e devolve `{"reveals_answer": bool, "evidence": str}`; na dúvida, `true`. Ele só roda depois que a fala passa nas regras do código (F1 por regra, F2, F4, F5 e F6).

O que a fala deve fazer em cada `kind`:

| `kind` | Situação | A fala deve |
|---|---|---|
| `new_objective` | Objetivo novo | Abrir o objetivo na linguagem da fase |
| `insist` | **Insistência**: no assunto, sem cumprir | Tentar de outro ângulo, na mesma fase |
| `reorient` | **Reorientação**: fora do assunto | Reconhecer o que o aluno disse e trazê-lo de volta ao objetivo |
| `confirm` | Lacuna vazia por falta de confiança | Fazer uma pergunta curta que confirme se o aluno domina o conceito |
| `clarify` | **Subobjetivo de esclarecimento** | Expor o equívoco com um caso concreto, sem dizer que está errado |
| `relieve_load` | **Subobjetivo de alívio de carga** | Simplificar e organizar o conceito, com menos passos |
| `reinforce` | Subobjetivo de reforço | Trabalhar a lacuna na fase pedida |
| `skipped` | Depois de um **Objetivo pulado** | Confirmar o pedido e apresentar o próximo objetivo |
| `free` | Mensagem sem objetivo (L7) | Atender ao pedido do aluno na fase escolhida |

Toda fala precisa:

- **F1.** não entregar a resposta: nenhuma resposta final, conta resolvida ou regra dada pronta;
- **F2.** ter no máximo 3 frases e uma única pergunta, no fim;
- **F3.** usar os dados concretos do aluno, como os números ou o exemplo que ele trouxe;
- **F4.** repetir `kind` e `phase` iguais aos pedidos, o que o código confere;
- **F5.** ter o exemplo verificado com `check_test_case`, quando propuser um;
- **F6.** não repetir uma intervenção recente;
- **F7.** ter tom acolhedor e direto, sem elogio vazio e sem concordar com algo errado.

## Carga e reflexão

A carga cognitiva e a profundidade de reflexão não são pedidas ao modelo como nota única. O modelo responde a itens de sim/não sobre sinais observáveis, cada um com trecho, e o código converte as respostas em um decimal de 0 a 1 (itens marcados ÷ total), que é o valor esperado pelo `CognitiveProfile`.

**Carga cognitiva no texto.** O aluno…

| # | Sinal |
|---|---|
| c1 | diz explicitamente que está confuso ("não entendi", "tô perdido") |
| c2 | expressa frustração ou vontade de desistir |
| c3 | pede a resposta pronta ou ajuda sem tentar nada |
| c4 | relata tentativa e erro sem hipótese ("troquei tudo") |
| c5 | contradiz o que disse na mensagem anterior |
| c6 | escreve de forma fragmentada ou abandona a frase |

**Profundidade de reflexão.** O aluno…

| # | Sinal |
|---|---|
| r1 | descreve o que aconteceu |
| r2 | explica por que aconteceu |
| r3 | compara com o que esperava ou com outra abordagem |
| r4 | formula uma regra ou generalização |
| r5 | propõe um teste ou experimento |
| r6 | avalia o próprio raciocínio ("eu pensei que…, mas…") |

**Carga cognitiva no comportamento**, calculada pelo código:

| Sinal | Fonte |
|---|---|
| Tentativas no assunto sem cumprir | `insistance_counter` |
| Mensagens fora do assunto seguidas | `offtopic_counter` |
| Pedidos de ajuda | `message_type == Request_help` |
| Mensagens ficando mais curtas | tamanho das últimas mensagens |
| Mesmo equívoco reaparecendo | mensagens do `Misconception` |

A carga do comportamento é a média simples dos cinco sinais, cada um entre 0 e 1: os dois contadores dividem pelo limite que dispara a decomposição (`insistance_threshold`, `offtopic_n`); os pedidos de ajuda são a fração das últimas `behavior_window` mensagens (3, a atual incluída); a mensagem curta vale 1 quando tem no máximo `shortening_ratio` (0,5) do tamanho médio das anteriores; o equívoco que reaparece vale 1 quando a mensagem atinge um equívoco já ativo. A profundidade de reflexão gravada no perfil metacognitivo (`reflection_depth_avg`) é a média corrente da fração de itens r1 a r6 marcados em cada mensagem.

A carga final é `α × carga_do_texto + (1 − α) × carga_do_comportamento`, com α = 0,5 no início, e é comparada com `cognitive_load_limiar` (0,6) para disparar o subobjetivo de alívio de carga.

Os itens acima são a lista da primeira versão. Validá-los com anotadores é desejável, mas não bloqueia a implementação. Com 6 itens, o decimal só assume 7 valores, e os pesos iguais são provisórios.

## Critérios de aceitação

A avaliação usa um **conjunto rotulado**: de 50 a 100 mensagens sobre frações, cada uma com o valor esperado de cada campo (tipo, conceitos e relações tocados, equívocos, itens dos checklists e "cumpre o objetivo X?"), rotuladas por duas pessoas de forma independente. Quando os anotadores discordam num item, a definição do item é reescrita antes de se mexer no prompt.

O conjunto inclui casos difíceis: aluno confiante e errado, aluno certo e inseguro, pedido da resposta pronta, mudança de assunto, apelo à autoridade, dois equívocos na mesma mensagem e resposta certa por acaso.

| Prompt | Métricas | Aceito quando |
|---|---|---|
| `tracker` | acurácia de `message_type`; precisão e cobertura de conceitos, relações e equívocos; acurácia e κ por item dos checklists | a tabela de métricas é apresentada ao grupo e nenhum campo piora em relação à versão anterior |
| `fulfilment`, `reinforcement_fulfilment` | acurácia e taxa de falso "cumpriu" | a taxa de falso "cumpriu" é medida e aceita pelo grupo |
| `facilitator_<fase>` | aprovação em F1–F7 | ≥ 90 % de 30 intervenções aprovadas, cobrindo todos os `kind` |
| todos | tempo por chamada e número de tentativas (do log) | registrados na tabela de cada versão |

Cada nova versão de prompt gera uma linha na tabela de comparação entre versões.

## Pendências

- O tempo de resposta do aluno ainda não é medido pela interface. Se for, ele entra como sinal de comportamento na carga cognitiva.
- Opções a avaliar quando houver conjunto rotulado: exemplos recuperados por similaridade (*few-shot* dinâmico), comparação com a mensagem anterior para medir tendência de carga, e log-probabilidades de "sim/não" como confiança, se o Ollama as expuser junto com a saída estruturada.
