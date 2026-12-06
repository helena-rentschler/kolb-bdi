# Tutor Kolb-BDI

Tutor multiagente que conduz o aluno pelo ciclo de Kolb. Agentes BDI (MASPY) decidem cada intervenção a partir das evidências que tiram das mensagens do aluno.

## Objetivos

**Objetivo de aprendizagem**:
Um nó da árvore de objetivos: o que o aluno deve aprender, ligado a conceitos e relações do grafo de conhecimento.
No código: `Objective`.
_Evitar_: objetivo (sem qualificador), meta

**Objetivo atual**:
O **Objetivo de aprendizagem** em que a sessão está agora.
No código: `current_goal`, com o id em `current_goal_id`.
_Evitar_: objetivo corrente

**Subobjetivo**:
Um **Objetivo de aprendizagem** criado embaixo de outro, para decompô-lo ou para esclarecer um **Equívoco**.
No código: `Objective` dentro da `ObjectiveTree`.
_Evitar_: objetivo de aprendizagem filho

**Fase de Kolb**:
Uma das quatro etapas do ciclo de Kolb: Experiência Concreta (EC), Observação Reflexiva (OR), Conceitualização Abstrata (CA) e Experimentação Ativa (EA). Todo **Objetivo de aprendizagem**, subobjetivos incluídos, tem exatamente uma fase. Em operação normal, um objetivo com filhos tem quatro **Subobjetivos**, um por fase. As exceções são os subobjetivos criados durante a sessão (**Subobjetivo de esclarecimento**, **Subobjetivo de reforço** e **Subobjetivo de alívio de carga**): desses, são criados de um a quatro.
No código: `kolbPhase`.

**Decomposição**:
A quebra do **Objetivo atual** em um a quatro **Subobjetivos de reforço**, cada um numa **Fase de Kolb** diferente, para fechar uma **Lacuna**. O LLM escolhe as fases de que a lacuna precisa. A primeira é sempre a EC. Acontece quando o aluno trava no assunto ou responde fora do assunto repetidas vezes.
_Evitar_: quebra em subtópicos

**Lacuna**:
Os conceitos e relações fracos que motivam uma **Decomposição**: os de menor **Domínio** entre os que têm **Confiança** suficiente. Saem da última mensagem do aluno quando ele trava no assunto, e do **Objetivo atual** quando ele responde fora do assunto. Se nenhum tiver confiança suficiente, a lacuna está vazia. A lacuna fecha quando o LLM considera cumpridos os **Subobjetivos de reforço** que faltavam.

**Subobjetivo de reforço**:
Cada um dos **Subobjetivos** (de um a quatro) criados numa **Decomposição**. Fica um nível abaixo da profundidade normal de trabalho da árvore, e nunca passa da profundidade máxima.
_Evitar_: subobjetivo de emergência

**Subobjetivo de esclarecimento**:
Um **Subobjetivo** criado para tratar um **Equívoco** relevante para o **Objetivo atual**.

**Subobjetivo de alívio de carga**:
Um único **Subobjetivo** na fase CA, criado quando a carga cognitiva do aluno passa do limiar.

**Objetivo cumprido**:
Um **Objetivo de aprendizagem** (ou **Subobjetivo**) que uma **Evidência** cumpre, segundo a análise textual da mensagem do aluno feita pelo LLM. Por exemplo: o aluno respondeu corretamente a pergunta do objetivo. Não depende de **Domínio** nem de **Confiança**.
_Evitar_: objetivo concluído, objetivo atingido

**Objetivo pulado**:
Um **Objetivo de aprendizagem** que o aluno pediu para encerrar sem cumprir. Não conta como **Objetivo cumprido** e pode ser retomado depois.
_Evitar_: objetivo abandonado, objetivo encerrado

**Goal BDI**:
Um objetivo de um agente MASPY, que dispara um plano. Não tem relação com **Objetivo de aprendizagem**.
No código: `Goal`.
_Evitar_: objetivo (sem qualificador)

## Avaliação

**Turno**:
Uma mensagem do aluno mais a resposta do tutor a ela. É identificado pelo id da mensagem do aluno. Toda mensagem do aluno abre um turno, mesmo quando a resposta não passa pelo Facilitador.
_Evitar_: interação, rodada

**Evidência**:
O resultado da avaliação de uma mensagem do aluno. Diz se a mensagem **cumpre** o **Objetivo atual** e se refere a conceitos e relações do grafo.
No código: `Evidence`.
_Evitar_: alvo, critério

**Relevância para o objetivo**:
Quanto os conceitos e relações de uma **Evidência** ou de um **Equívoco** coincidem com os do **Objetivo atual**. Conceitos importantes e pouco dominados pesam mais. Abaixo de um limiar, a mensagem é considerada fora do assunto.
No código: `relevance_to_objective`.
_Evitar_: pertinência, aderência

**Fora do assunto**:
Uma mensagem cuja **Relevância para o objetivo** fica abaixo do limiar.
_Evitar_: off-topic

**Reorientação**:
A intervenção que traz o aluno de volta ao **Objetivo atual**, na mesma **Fase de Kolb**, depois de uma mensagem **Fora do assunto**.

**Insistência**:
Repetir o **Objetivo atual** na mesma **Fase de Kolb** depois de uma mensagem no assunto que não o cumpre.
No código: `insistance_counter`.

**Equívoco**:
Um erro de entendimento detectado nas mensagens de um aluno, ligado a conceitos e relações do grafo. Pode estar ativo ou resolvido. Está resolvido quando o **Subobjetivo de esclarecimento** criado para ele é encerrado. Não existe catálogo de equívocos: cada equívoco é de um aluno.
No código: `Misconception`.
_Evitar_: erro, concepção errada, equívoco do catálogo

**Domínio**:
Quanto o aluno domina um conceito ou uma relação do grafo, de 0 a 1, começando em 0. Sobe quando um **Objetivo cumprido** envolve o conceito e desce quando um **Equívoco** o envolve. Só mencionar o conceito não muda o domínio.
No código: `mastery`.

**Confiança**:
Quanto o tutor confia na estimativa de **Domínio** de um conceito ou relação, de 0 a 1, começando em 0. Sobe a cada mensagem que traz evidência sobre o conceito e nunca desce. Um aluno que erra o mesmo conceito várias vezes tem domínio baixo e confiança alta. É a única confiança do modelo.
No código: `Concept.confidence` / `Relation.confidence`.
_Evitar_: confiança da avaliação, confiança do aluno
