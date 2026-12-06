# O tutor Kolb-BDI

Este documento descreve como o tutor funciona: o que ele tenta fazer com o aluno, como o raciocínio se divide entre os agentes e o modelo de linguagem, e como cada decisão é tomada ao longo de uma sessão. Ele reúne o que o grupo definiu até 6 de dezembro de 2026. Os termos em **negrito** têm definição precisa no glossário (`GLOSSARY.md`, nesta pasta), e o fluxo completo está no diagrama de atividades do Lucid ("Kolb-MAS-BDI", página Atividade).

## A ideia

O tutor conduz o aluno por um assunto, como frações, seguindo o ciclo de aprendizagem de Kolb. Em vez de explicar o conteúdo, ele propõe objetivos pequenos e faz o aluno passar por quatro fases para cada um: viver o problema (Experiência Concreta, EC), observar o que aconteceu (Observação Reflexiva, OR), formular a regra (Conceitualização Abstrata, CA) e testá-la num caso novo (Experimentação Ativa, EA).

O tutor é feito para conceitos de ensino fundamental e, no máximo, médio. A conversa é só em texto: o aluno não envia código, e o tutor não executa nada que o aluno escreva.

O sistema é um conjunto de agentes BDI escritos em MASPY. Eles compartilham um ambiente cognitivo que guarda o que o tutor sabe sobre o aluno e sobre o assunto. Um modelo de linguagem local, o `qwen3:8b` via Ollama, entra em pontos específicos para fazer o que agentes simbólicos não fazem bem: ler o texto do aluno, julgar se uma resposta está correta e escrever a fala do tutor.

A divisão de trabalho é o princípio central do projeto. **O LLM interpreta, julga e redige; o BDI decide.** O modelo nunca escolhe a próxima fase, o próximo objetivo ou o momento de mudar de estratégia. Ele responde perguntas concretas, sempre preenchendo um formulário com estrutura fixa, e os números que guiam as decisões (domínio, confiança, relevância) são calculados pelo código. Sempre que houve duas formas de resolver algo, o grupo preferiu a mais simples.

## O que o tutor sabe sobre o aluno

O ambiente guarda duas estruturas principais.

O **grafo de conhecimento** descreve o assunto em conceitos e relações. Em frações, por exemplo, há conceitos como "numerador", "denominador" e "frações equivalentes", ligados por relações como "o numerador conta partes do denominador". Cada conceito e cada relação tem uma importância para o assunto e dois números sobre o aluno: o **Domínio**, que diz quanto o aluno sabe daquilo, e a **Confiança**, que diz quanto o tutor confia nessa estimativa. É a única confiança do modelo; evidências e equívocos não têm confiança própria.

A **árvore de objetivos** organiza o que o aluno deve aprender. Cada nó é um **Objetivo de aprendizagem** com exatamente uma Fase de Kolb e ligado a conceitos e relações do grafo. Em operação normal, um objetivo com filhos tem quatro, um por fase, de modo que o ciclo de Kolb se repete em cada nível. Durante a sessão, o tutor pode criar subobjetivos extras, de um a quatro por vez, para lidar com dificuldades. O objetivo em que a sessão está é o **Objetivo atual**.

Por enquanto o grafo e a árvore de frações são escritos à mão e carregados de arquivos. A geração dos dois pelo LLM, a partir do que o aluno diz que quer aprender, está em teste e entra depois.

Além disso, o ambiente guarda as mensagens da conversa, as **Evidências** tiradas de cada uma, os **Equívocos** do aluno e os perfis cognitivo e metacognitivo (carga cognitiva e profundidade de reflexão). Um equívoco é sempre de um aluno específico: não existe um catálogo de erros comuns.

## Como o domínio e a confiança mudam

Os dois números começam em zero para todo conceito e toda relação.

O domínio só muda em dois momentos. Quando o aluno cumpre um objetivo, o domínio dos conceitos desse objetivo sobe 30% do que falta para chegar a 1. Quando aparece um equívoco, o domínio dos conceitos envolvidos perde 30% do valor atual. Assim, três acertos seguidos levam um conceito de 0 a 0,30, 0,51 e 0,66, e um erro logo depois o derruba para 0,46. Cada evento conta menos à medida que o valor se aproxima do limite, e o domínio nunca sai do intervalo de 0 a 1. Só mencionar um conceito não muda o domínio, porque o modelo tende a dar crédito ao aluno por coisas que ele não demonstrou.

A confiança cresce com a quantidade de evidência. Cada vez que uma mensagem toca um conceito, seja citando-o, seja num equívoco ou num objetivo cumprido, a confiança sobe 30% do que falta para 1, e nunca desce. Depois de três mensagens sobre o mesmo conceito, a confiança passa de 0,6, o limiar a partir do qual o tutor considera que conhece o aluno naquele ponto. Um aluno que erra o mesmo conceito várias vezes fica com domínio baixo e confiança alta: o tutor tem certeza de que ele não sabe, e é exatamente esse o conceito que merece atenção.

A primeira ideia era medir a confiança rodando a interpretação três vezes e vendo se as respostas concordavam. Num teste anterior, porém, as três rodadas concordaram até nos erros, e o custo triplicava o tempo de cada mensagem. A comparação entre rodadas ficou como experimento para quando houver um conjunto de mensagens rotuladas à mão que permita medir se ela realmente indica acerto.

## Uma sessão do começo ao fim

### O começo

A interface mostra uma mensagem de boas-vindas, e a primeira coisa que o aluno escreve é tratada como a sua intenção de aprendizagem. O Communicator, que só recebe, registra e encaminha mensagens, grava essa intenção no ambiente. O Tracker percebe a intenção e monta o grafo de conhecimento. O Orchestrator percebe que o grafo está pronto, monta a árvore de objetivos e escolhe o primeiro objetivo, que é sempre da fase EC. Em seguida ele pede ao Facilitator dessa fase que apresente o objetivo ao aluno.

### Cada mensagem do aluno

Depois do começo, toda mensagem do aluno vai ao **Tracker**. Ele lê a mensagem com o LLM e registra o que ela mostra: se é uma resposta, uma pergunta, um pedido de exemplo ou de ajuda; quais conceitos e relações do grafo o aluno mencionou ou usou; se apareceu algum equívoco, novo ou já conhecido; e sinais de carga cognitiva e de reflexão. Toda afirmação sobre o aluno precisa vir acompanhada do trecho literal da mensagem que a sustenta, e o código recusa trechos que não existem. Com isso, o Tracker atualiza a confiança, o domínio nos casos de equívoco, os perfis e cria a evidência.

O **Orchestrator** decide o que fazer com essa evidência. Primeiro ele olha para o aluno: se a carga cognitiva passou do limiar, cria um subobjetivo de alívio de carga na fase CA, que simplifica e organiza o conteúdo. Se apareceu um equívoco relevante para o objetivo atual, cria um subobjetivo de esclarecimento para tratá-lo. Se a mensagem não é uma resposta, mas uma pergunta ou um pedido, o LLM escolhe qual facilitador atende melhor, sem ligação com o objetivo.

Quando a mensagem é uma resposta, o Orchestrator pede ao LLM um julgamento: a resposta cumpre o objetivo atual? Esse julgamento é textual, como um professor corrigindo uma resposta, e é a única definição de **Objetivo cumprido**. Ele não depende do domínio nem da confiança. Na dúvida, o modelo deve dizer que não, porque o erro mais caro é deixar o aluno avançar sem ter entendido. Se o objetivo foi cumprido, ele é encerrado, o domínio dos seus conceitos sobe e o tutor passa para a próxima Fase de Kolb.

Se a resposta não cumpriu o objetivo, o que acontece depende de quanto ela tem a ver com o assunto.

### Quando o aluno está no assunto, mas não chega lá

A **Relevância para o objetivo** mede quanto os conceitos que o aluno tocou coincidem com os do objetivo atual. Cada conceito tem um peso que cresce com a importância e com o quanto o aluno ainda não o domina, e diminui quando a estimativa é incerta. A relevância é a fração do peso total que cai dentro do objetivo. Abaixo de 0,5, a mensagem é considerada fora do assunto.

Quando a relevância é alta e o aluno não cumpriu o objetivo, o tutor **insiste**: tenta de novo, na mesma fase, por outro ângulo. Se depois de duas tentativas o aluno continua travado, o tutor procura a **Lacuna**, isto é, os conceitos e relações da última mensagem com o menor domínio, considerando só aqueles em que a confiança já é suficiente. A ideia é atacar o ponto mais fraco que o tutor realmente conhece.

Com a lacuna em mãos, o tutor faz uma **Decomposição**: quebra o objetivo atual em um a quatro subobjetivos de reforço, cada um numa fase diferente. O LLM escolhe de quais fases a lacuna precisa, mas a primeira é sempre a EC, porque o aluno precisa voltar a viver o problema antes de refletir sobre ele. Esses subobjetivos ficam um nível abaixo da profundidade normal da árvore e nunca passam da profundidade máxima. Nesse nível, o LLM julga a cada mensagem quais subobjetivos de reforço a resposta cumpre, e a lacuna fecha quando todos os que faltavam forem cumpridos.

Pode acontecer de a lacuna estar vazia, porque nenhum conceito tem confiança suficiente: o tutor ainda não sabe onde está a dificuldade. Nesse caso, em vez de decompor às cegas, ele faz uma pergunta de confirmação na mesma fase, que serve justamente para juntar evidência.

### Quando o aluno sai do assunto

Com relevância baixa, o tutor faz uma **Reorientação**: reconhece o que o aluno disse e o traz de volta ao objetivo, na mesma fase. Se o aluno sai do assunto duas vezes seguidas, o tutor também procura a lacuna, agora entre os conceitos do próprio objetivo, e decompõe da mesma forma.

Os dois contadores, o de insistência e o de mensagens fora do assunto, zeram sempre que o objetivo atual muda. O de fora do assunto também zera quando o aluno volta a responder dentro do assunto.

### Quando o aluno quer parar

O aluno pode pedir para encerrar o objetivo atual. A interface sinaliza o pedido, o Communicator o registra no ambiente, e o Orchestrator marca o objetivo como **pulado** e passa para a próxima fase. Um objetivo pulado não conta como cumprido, não mexe no grafo e pode ser retomado depois.

### A fala do tutor

Toda resposta ao aluno é escrita por um **Facilitator**. Há um para cada Fase de Kolb, como no projeto original, cada um com o seu próprio prompt. O Orchestrator manda ao facilitador da fase um pedido de redação que diz que tipo de intervenção é necessária (apresentar um objetivo novo, insistir, reorientar, confirmar, esclarecer um equívoco, aliviar a carga, reforçar, confirmar um objetivo pulado ou atender um pedido livre), junto com o objetivo, o foco e o histórico recente.

A fala deve fazer o aluno pensar, sem entregar a resposta: no máximo três frases, uma única pergunta no fim, usando os dados concretos que o próprio aluno mostrou. Se propuser um exemplo para o aluno testar a ideia, ele é verificado por uma ferramenta antes de ir para o aluno. O tom é acolhedor e direto, sem elogio vazio e sem concordar com algo errado, mesmo quando o aluno apela para a autoridade de um professor.

## Os pontos em que o LLM entra

São oito, sempre com um formulário próprio:

1. o Tracker monta o grafo a partir da intenção do aluno;
2. o Orchestrator monta a árvore de objetivos;
3. o Tracker interpreta cada mensagem;
4. o Orchestrator julga se a resposta cumpre o objetivo atual;
5. o Orchestrator julga quais subobjetivos de reforço a resposta cumpre;
6. o Orchestrator escolhe as fases de uma decomposição;
7. o Orchestrator escolhe o facilitador para uma mensagem que não é resposta;
8. o Facilitator escreve a fala.

A interpretação e o julgamento ficam em chamadas separadas de propósito: interpretar a mensagem é papel do Tracker, e decidir se um objetivo foi cumprido é gestão de objetivos, papel do Orchestrator.

Os prompts são montados do zero a cada chamada, a partir do estado do ambiente, para que o modelo não perca as regras ao longo da conversa. Os conceitos, relações e equívocos aparecem com identificadores, e o formulário só aceita esses identificadores. Os prompts ficam em arquivos versionados, e cada mudança é avaliada contra a versão anterior.

Medir carga cognitiva pedindo uma nota ao modelo não funcionou: ele confunde estar errado com estar confuso. A abordagem escolhida combina uma lista de sinais observáveis no texto, respondidos com sim ou não, com sinais de comportamento que o próprio código mede, como os contadores, os pedidos de ajuda e mensagens cada vez mais curtas. A lista de sinais ainda não foi validada e entra numa primeira versão como está.

## Parâmetros

Todos os limiares e taxas são sugestões iniciais, a calibrar com o uso. Estão no diagrama e num módulo de constantes do código.

| Parâmetro | Valor | Papel |
|---|---|---|
| `relevance_limiar` | 0,5 | Abaixo disso, a mensagem está fora do assunto |
| `relevance_confidence_floor` | 0,5 | Peso mínimo de um conceito ainda sem confiança |
| `confidence_min` | 0,6 | Confiança necessária para um conceito entrar na lacuna |
| `insistance_threshold` | 2 | Tentativas no assunto antes de decompor |
| `offtopic_n` | 2 | Mensagens fora do assunto seguidas antes de decompor |
| `cognitive_load_limiar` | 0,6 | Carga que dispara o alívio de carga |
| `operation_depth` | 3 | Profundidade normal de trabalho da árvore |
| `max_depth` | 4 | Profundidade máxima, onde ficam os subobjetivos de reforço |
| `llm_rounds` | 1 | Interpretações por mensagem |
| `mastery_alpha` | 0,3 | Quanto o domínio sobe por objetivo cumprido |
| `mastery_beta` | 0,3 | Quanto o domínio cai por equívoco |
| `confidence_gamma` | 0,3 | Quanto a confiança sobe por evidência |

## Como os agentes são programados

O MASPY é um framework BDI, e os agentes precisam ser escritos como agentes, não como funções Python. Cada decisão do diagrama vira um conjunto de planos para o mesmo gatilho, cada um com um contexto diferente que funciona como filtro: o plano só roda se as crenças daquele momento o permitirem. As percepções do ambiente viram crenças dos agentes automaticamente, então elas não devem ser copiadas para crenças próprias; são usadas diretamente no contexto dos planos. Cada etapa de um processo vira um objetivo do agente, e quando uma ação no ambiente não pode ser realizada, ela falha e um plano de falha trata o caso.

O diagrama de atividades mostra o sistema numa visão geral. Tudo o que está nele precisa existir, mas cada nó pode se desdobrar em vários planos e objetivos, e haverá planos que o diagrama não mostra.

## Onde a implementação está

A primeira implementação entrou na `main` pelo PR [helena-rentschler/kolb-bdi#1](https://github.com/helena-rentschler/kolb-bdi/pull/1). Ela corrige o ambiente, que na versão anterior não conseguia ler nem gravar percepções, e implementa o modelo descrito aqui: domínio e confiança, relevância e lacuna, estados e tipos de objetivo, a intenção de aprendizagem, o pedido para encerrar, os contadores e o grafo e a árvore do assunto de exemplo (bubble sort no PR; depois trocado por frações, em `data/fracoes/`). O início da sessão já funciona de ponta a ponta com os três primeiros agentes: a intenção gera o grafo, a árvore é montada, o primeiro objetivo EC é escolhido, e pedidos para encerrar avançam pelas fases.

Algumas escolhas foram feitas no código e ainda precisam do aval do grupo. A lacuna considera só os conceitos com o menor domínio, e não os k mais fracos. Um objetivo precisa de pelo menos um conceito ou uma relação, e não dos dois. Um equívoco só fica resolvido quando o subobjetivo de esclarecimento é cumprido, não quando é pulado. E o primeiro objetivo da sessão é o primeiro objetivo da fase EC no nível mais baixo da árvore.

Ainda faltam as chamadas ao LLM, os julgamentos do Orchestrator, os Facilitators, identificadores nos objetivos e a interface com o aluno. Os detalhes da camada de IA (contratos, modelos, RAG, ferramentas, avaliação) estão em `arquitetura_camada_ia.md`, e os prompts de cada agente em `prompts_agentes.md`.
