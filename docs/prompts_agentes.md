# Guia para os prompts dos agentes

**Para:** quem for responsável por escrever e avaliar os prompts dos agentes do tutor.
**Status:** v1 — 2026-12-06 — autor: Gabriel. Substitui o rascunho de 2026-12-03.
**Contexto:** os termos em **negrito** vêm do glossário (`GLOSSARY.md`, nesta mesma pasta). O fluxo segue o diagrama de atividades no Lucid ("Kolb-MAS-BDI"). A arquitetura da camada de IA está em `arquitetura_camada_ia.md`, também nesta pasta, e os pontos de chamada **L1–L8** citados aqui são os da seção "Onde o LLM entra" daquele documento.

---

## 1. Objetivo geral

Escrever os prompts que fazem o LLM local (`qwen3:8b`, via Ollama) **interpretar** as mensagens do aluno, **julgar** se um objetivo foi cumprido e **redigir** as intervenções, e **provar com dados** que eles funcionam.

Divisão de papéis que todo prompt precisa respeitar:

- **O LLM interpreta, julga e redige. O BDI decide.** Nenhum prompt pede ao modelo a próxima fase, o próximo objetivo ou se é hora de decompor. Isso é dos planos do Orchestrator.
- **O LLM devolve formulários, não texto livre.** O código monta o JSON Schema e o Ollama obriga o modelo a preenchê-lo. O prompt explica *como* preencher cada campo.
- **O código calcula os números.** O modelo não dá domínio, confiança nem relevância. Ele responde perguntas concretas (sim/não, escolha numa lista, trecho da mensagem).

## 2. Regras que valem para todos os prompts

1. **Cada chamada é montada do zero** a partir do ambiente: objetivo atual, conceitos e relações, equívocos ativos do aluno e as últimas mensagens. Isso evita que o modelo "esqueça" as regras ao longo da sessão (slide 5).
2. **Ids fechados.** Conceitos, relações, equívocos e subobjetivos aparecem no prompt com id e descrição curta, e o formulário só aceita esses ids. A única exceção é `"new"`, para um **Equívoco** que o aluno ainda não tinha. **Não há catálogo de equívocos.**
3. **Toda afirmação sobre o aluno vem com o trecho literal** da mensagem que a sustenta. O código recusa trechos que não existem na mensagem.
4. **Autoridade não conta.** "Meu professor disse" não torna nada correto (bajulação, slide 5). Isso precisa estar escrito nos prompts do Tracker e do cumprimento.
5. **Português**, porque os alunos escrevem em português.
6. **Prompts são versionados** em arquivos (`tracker_v1.md`, `fulfilment_v1.md`...), nunca escritos dentro do código. O log registra qual versão foi usada.
7. **Uma mudança por vez.** Mudou o prompt, rode o conjunto rotulado de novo e compare com a versão anterior (§8).

---

## 3. Tracker: interpretar a mensagem (L3)

**Objetivo:** ler a última mensagem do aluno e registrar o que ela mostra, sem julgar se o objetivo foi cumprido e sem opinar sobre o que fazer.

**Entradas:** a mensagem; o objetivo atual com seus conceitos e relações; os conceitos e relações do grafo (ids e descrição); os equívocos **ativos** do aluno; as 2–3 mensagens anteriores.

**Roda uma vez por mensagem.** A **Confiança** dos conceitos tocados sobe pela contagem de evidências, feita pelo código (arquitetura §5.1). Rodar 3 vezes e medir a concordância fica como experimento, a avaliar com o conjunto rotulado (§8).

| Campo | O que é | Cuidado |
|---|---|---|
| `message_type` | Question / Answer / Request_example / Request_help | "Acho que eu poderia repetir as passadas?" é `Answer` em forma de pergunta. Defina cada tipo com 2 exemplos. |
| `concept_ids` / `relation_ids` | Conceitos e relações do grafo que a mensagem toca | Só o que o aluno **menciona ou usa**. No teste de 2026-12-02, o modelo dava crédito a coisas não mencionadas. |
| `misconceptions` | Lista de equívocos: id de um equívoco ativo do aluno que reapareceu, ou `"new"` com descrição e conceitos/relações | Peça **todos**, não só o principal. A mensagem pode ter dois. |
| `load_signals` | Checklist de carga cognitiva (§6) | O pior campo no teste: o modelo confunde "estar errado" com "estar confuso". |
| `reflection_signals` | Checklist de profundidade de reflexão (§6) | No teste, ele subestimava a profundidade. |

**O que saiu em relação à versão anterior:** o resultado por conceito (`Met / Contradicted / No_evidence`) e o catálogo de equívocos. Quem julga se o objetivo foi cumprido agora é a §4.1.

## 4. Orchestrator: julgamentos pontuais (L4–L7)

O Orchestrator decide por planos BDI. Em quatro nós do diagrama, porém, ele pede um **julgamento** ao LLM. Cada um é uma chamada curta, com formulário próprio.

### 4.1 A evidência cumpre o objetivo atual? (L4)

**Entradas:** a descrição do objetivo atual (o que o aluno deve mostrar), a fase de Kolb, a mensagem.
**Saída:** `fulfilled: bool` + `quote`.

- Esta é a **única** definição de **Objetivo cumprido**. Ela não olha para o grafo.
- O erro mais caro é o **falso "cumpriu"**: o aluno avança sem ter entendido. Na dúvida, o prompt deve preferir `false`.
- Mostre exemplos de "cumpre" e "não cumpre" para objetivos de cada fase. Cumprir um objetivo de EC é diferente de cumprir um de CA.

### 4.2 Quais subobjetivos de reforço a evidência cumpre? (L5)

**Entradas:** os **Subobjetivos de reforço** ainda abertos (id, fase, descrição) e a mensagem.
**Saída:** `fulfilled_ids` + um `quote` por id.
Uma mensagem pode cumprir vários de uma vez. Quando todos os que faltavam são cumpridos, a **Lacuna** fecha.

### 4.3 De quais fases a lacuna precisa? (L6)

**Entradas:** os conceitos e relações da lacuna e a mensagem que levou à decomposição.
**Saída:** de 1 a 4 fases, sem repetir. **A primeira é sempre a EC**, e o formulário garante isso.

### 4.4 Qual facilitador para uma mensagem sem objetivo? (L7)

É usado quando a mensagem não é uma resposta (`message_type` diferente de `Answer`), por exemplo uma pergunta ou um pedido de exemplo.
**Entradas:** a mensagem e o assunto.
**Saída:** a fase de Kolb mais adequada para atender ao pedido.

## 5. Facilitator: redigir a intervenção (L8)

**Objetivo:** transformar o pedido do Orchestrator numa fala curta para o aluno, que o faça pensar sem entregar a resposta.

**Entrada:** o `compose Goal` (arquitetura §3.3): `kind`, `phase`, objetivo atual, foco (equívoco ou lacuna) e histórico.

Cada `kind` pede uma intervenção diferente:

| `kind` | Situação | A fala deve |
|---|---|---|
| `new_objective` | Objetivo novo | Abrir o objetivo na linguagem da fase |
| `insist` | **Insistência**: no assunto, não cumpriu | Tentar de outro ângulo, na mesma fase |
| `reorient` | **Reorientação**: fora do assunto | Reconhecer o que o aluno disse e trazê-lo de volta ao objetivo |
| `confirm` | Lacuna vazia: falta confiança | Fazer uma pergunta curta que confirme se o aluno domina o conceito |
| `clarify` | **Subobjetivo de esclarecimento** | Expor o **Equívoco** com um caso concreto, sem dizer que está errado |
| `relieve_load` | **Subobjetivo de alívio de carga** (CA) | Simplificar e organizar o conceito, com menos passos |
| `reinforce` | **Subobjetivo de reforço** | Trabalhar a lacuna na fase pedida |
| `skipped` | Depois de um **Objetivo pulado** | Confirmar o pedido e apresentar o próximo objetivo |
| `free` | Mensagem sem objetivo (L7) | Responder ao pedido do aluno na fase escolhida |

**Saída (formulário):** `{"text": ..., "kind": ..., "phase": ..., "test_case": [...] | null}`.

**Checklist de cada saída** (serve também para avaliar):
- [ ] **Não entrega a resposta.** Nenhum código corrigido, nenhuma regra dada pronta.
- [ ] **Uma pergunta só**, no fim, em no máximo 3 frases.
- [ ] **Usa os dados concretos do aluno** (a lista, a saída que ele mostrou).
- [ ] **Corresponde ao `kind` e à `phase`** pedidos. O código confere.
- [ ] **Caso de teste verificado** com `check_test_case`, se propuser um.
- [ ] **Não repete** uma intervenção recente.
- [ ] **Tom:** acolhedor e direto, sem elogio vazio e sem concordar com algo errado.

## 6. Communicator: sem LLM

O Communicator só recebe, registra, encaminha e apresenta. As decisões que antes eram dele foram para outros lugares:
- "A sessão já tem objetivo?" é uma checagem do código.
- "Está fora do assunto?" é a **Relevância para o objetivo**, calculada pelo código no Orchestrator.
- A primeira mensagem (a intenção) não passa pelo Tracker. Ela vira `env.learning_intent`, e o Tracker monta o grafo a partir dela (L1).

---

## 7. Carga cognitiva e profundidade de reflexão: como medir

Uma nota única ("de 1 a 3, qual a carga?") obriga um modelo pequeno a fazer um julgamento holístico, e ele erra. Além disso, os próprios slides apontam que esses conceitos estão mal definidos. **Recomendação: A + C**, com pesos iguais no início.

### A. Checklist que vira decimal

O modelo responde **perguntas de sim/não sobre sinais observáveis**, cada uma com o trecho que a justifica. O código soma e divide pelo total, gerando o `float` de 0 a 1 que o `CognitiveProfile` espera.

**Carga cognitiva (sinais no texto)**

| # | O aluno… |
|---|---|
| c1 | diz explicitamente que está confuso ("não entendi", "tô perdido") |
| c2 | expressa frustração ou vontade de desistir |
| c3 | pede a resposta pronta ou ajuda **sem tentar** nada |
| c4 | relata tentativa e erro sem hipótese ("troquei tudo") |
| c5 | contradiz o que ele mesmo disse na mensagem anterior |
| c6 | escreve de forma fragmentada ou abandona a frase |

Regra que vai no prompt: **estar errado não é sinal de carga.** Um aluno confiante e errado tem carga baixa e um equívoco.

**Profundidade de reflexão**

| # | O aluno… |
|---|---|
| r1 | descreve o que aconteceu (observação) |
| r2 | explica **por que** aconteceu |
| r3 | compara com o que esperava ou com outra abordagem |
| r4 | formula uma regra ou generalização |
| r5 | propõe um teste ou experimento |
| r6 | avalia o próprio raciocínio ("eu pensei que…, mas…") |

Cuidados: os pesos são arbitrários no começo; os itens não são independentes; com 6 itens, o decimal só tem 7 valores possíveis.

### C. Sinais de comportamento, medidos pelo código

| Sinal | De onde vem |
|---|---|
| Tentativas no assunto sem cumprir | `insistance_counter` |
| Mensagens fora do assunto seguidas | `offtopic_counter` |
| Pedidos de ajuda | `message_type == Request_help` |
| Mensagens ficando mais curtas | tamanho das últimas mensagens |
| Mesmo equívoco reaparecendo | `Misconception.add_message` |

`carga_final = α × carga_do_texto + (1 − α) × carga_do_comportamento`

A carga final é comparada com `cognitive_load_limiar` (0,6) para disparar o **Subobjetivo de alívio de carga**.

### Outras opções (para depois)

- **Exemplos rotulados recuperados por similaridade** (*few-shot* dinâmico), quando o conjunto rotulado existir.
- **Comparação com a mensagem anterior** ("mais, igual ou menos confuso?"), se o Orchestrator quiser tendência.
- **Log-probabilidades** dos tokens "sim/não": dariam uma confiança de verdade. Falta verificar se o Ollama as expõe junto com a saída estruturada.

---

## 8. Como saber se um prompt está bom

1. **Conjunto rotulado:** 50–100 mensagens de bubble sort, cada uma com o rótulo esperado de cada campo: tipo, conceitos tocados, equívocos, itens do checklist e "cumpre o objetivo X?". **Dois anotadores** independentes.
2. **Concordância entre os anotadores** (κ de Cohen) por campo e por item. Se as duas pessoas discordam num item, reescreva a definição antes de mexer no prompt.
3. **Métricas do modelo contra o rótulo:**
   - `message_type`: acurácia;
   - conceitos/relações tocados e equívocos: precisão e cobertura;
   - cumprimento (L4): acurácia e taxa de **falso "cumpriu"**;
   - itens do checklist: acurácia e κ por item;
   - tempo por chamada e tentativas (estão no log).
4. **Mensagens difíceis de propósito:** aluno confiante e errado, aluno certo mas inseguro, pedido de código pronto, mudança de assunto, apelo à autoridade, dois equívocos numa mensagem, resposta certa por acaso.
5. **Comparar versões** do prompt na mesma tabela. Só aceitar a nova se não piorar nenhum campo de forma relevante.

## 9. Entregáveis

| # | Entregável | Pronto quando |
|---|---|---|
| 1 | Itens do checklist (carga e reflexão), com exemplo positivo e negativo de cada | κ ≥ 0,6 por item entre dois anotadores, numa amostra de 20 mensagens |
| 2 | Conjunto rotulado (50–100 mensagens) | Rotulado por duas pessoas, divergências discutidas |
| 3 | `tracker_v1` (L3) | Tabela de métricas no conjunto rotulado |
| 4 | `fulfilment_v1` (L4/L5) | Taxa de falso "cumpriu" medida e aceita pelo grupo |
| 5 | `facilitator_v1` (L8) | Checklist da §5 aprovado em ≥ 90% de 30 intervenções, cobrindo todos os `kind` |
| 6 | Relatório curto de comparação entre versões | Uma tabela por versão de prompt |

## 10. Questões em aberto

1. **Quais itens do checklist entram?** Adiada (2026-12-06), não obrigatória: a primeira versão usa a lista da §7 sem validação.
2. ~~**L4 junto de L3?**~~ Decidido (2026-12-06): separadas. O cumprimento é julgado pelo Orchestrator (L4); o Tracker só interpreta (L3).
3. ~~**Um prompt por facilitador ou um parametrizado?**~~ Decidido (2026-12-06): um Facilitator por fase de Kolb, como no projeto original, cada um com seu prompt (`facilitator_ec_v1`, `facilitator_or_v1`...).
4. **O tempo de resposta do aluno vai ser medido** pela interface? Isso muda os sinais de comportamento (C).
