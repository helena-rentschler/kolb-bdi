# Frontend do tutor (v1)

Spec da primeira interface do aluno (KAN-32). Para rodar: `python -m ui.app` (opções `--port`, `--host` e `--no-browser`).

## O que entra e o que fica de fora

A primeira versão tem quatro coisas: o **chat** com o tutor, a **trilha de objetivos** no topo, o **grafo de conhecimento** ao lado do chat e um botão **Sair**. Ela roda na máquina de quem testa, para um aluno por vez.

Também fica reservado na tela o espaço da **simulação**, onde no futuro vão aparecer páginas HTML geradas pelos agentes. Na v1 esse espaço só mostra que a simulação ainda não existe.

Ficam para depois: a própria simulação, login e várias sessões ao mesmo tempo, salvar e retomar uma sessão, os perfis cognitivo e metacognitivo e qualquer painel de depuração dos agentes.

## Framework: NiceGUI

A escolha é o [NiceGUI](https://nicegui.io). Os motivos:

- **O tutor fala quando quer, não só em resposta a um clique.** Os agentes MASPY rodam em threads próprias e a fala chega quando o Facilitator termina. O NiceGUI mantém um websocket aberto com o navegador, então a página atualiza assim que algo muda no ambiente. No Streamlit, usado no protótipo antigo (`kolb_mas/frontend/app.py`), a página é reexecutada do zero a cada interação, o que briga com um sistema de agentes que continua rodando em segundo plano.
- Já tem os componentes de que precisamos: `ui.chat_message`, `ui.echarts` (que desenha grafos com layout de forças), `ui.dialog`, `ui.timer`, e aceita HTML e CSS próprios para a trilha.
- Roda no mesmo processo Python que os agentes, então lê o ambiente direto, sem API HTTP no meio.

## Como a interface conversa com os agentes

### Um processo, uma sessão

O `Admin` do MASPY é um singleton e `start_system()` bloqueia até o fim. Por isso:

- cada processo tem **uma** sessão de tutor; abrir a página em outra aba mostra a mesma conversa;
- o sistema MASPY roda numa thread separada, iniciada quando o servidor sobe; o NiceGUI fica na thread principal.

### Entrada: a interface vira crenças do Communicator

O Communicator já tem os gatilhos. A interface só adiciona crenças nele (o `add` do agente é protegido por lock, então pode ser chamado de outra thread):

| Ação na interface | Crença adicionada |
| --- | --- |
| Página aberta pela primeira vez | `Belief("UI_started")` |
| Aluno envia uma mensagem | `Belief("Message_received", texto)` |

O pedido para encerrar o objetivo atual (`Belief("Finish_requested")`, que o marca como pulado) não tem botão na v1.

### Saída: a interface lê o ambiente

O ambiente é a fonte da verdade. A interface lê, a cada 0,5 s (`ui.timer`), uma foto do que mostra:

- a percepção `messages` (lista de `Message` com `id`, `role`, `content`);
- a percepção `objective_tree` (a `ObjectiveTree` com seus `Objective`);
- a percepção `current_goal_id`, que só existe depois do primeiro objetivo;
- a percepção `knowledge_graph` (conceitos e relações, com domínio, confiança e importância);
- a percepção `misconceptions`, para marcar os conceitos com equívoco ativo.

Só redesenha o que mudou: mensagens novas pelo `id`; trilha e grafo por uma assinatura simples (ids, status, objetivo atual, domínio arredondado).

Ler o ambiente em vez de depender dos planos `send_returned_message` e `update_ui` do Communicator, que ainda são `TODO`, deixa a interface independente da camada de IA, que vai ser reescrita. Se depois quisermos empurrar em vez de consultar, esses dois planos chamam uma ação do ambiente que avisa a interface, e o resto não muda.

A conversão do ambiente para o que a tela desenha fica em funções puras (`trail_from_tree`, `graph_from_knowledge`), testáveis sem navegador.

## A tela

```
   ┌ Diferenciar força… ┐
(Observe a simulação) → (Comparar as duas situações) → (Explique com suas palavras) → (Você consegue prever?)
                         └ terceira situação
┌───────────── Chat ─────────────┐   ┌──────── Grafo de conhecimento ────────┐
│   (Olá! O que quer aprender?)  │   │      numerador ── denominador         │
│ (qual a diferença entre…)      │   │            \        /                 │
│                       (…)      │   │           partes iguais               │
│                                │   └───────────────────────────────────────┘
│                                │   ┌──── Simulação (trabalho futuro) ──────┐
│ [ escreva aqui…        ] [➤]   │   │                                       │
└────────────────────────────────┘   └───────────────────────────────────────┘
                                                                       [Sair]
```

### Estilo

O público é do ensino fundamental, então a tela é amigável sem ser infantilizada:

- fonte arredondada (Nunito), tamanho de texto um pouco maior que o normal (16 px no chat);
- cantos bem arredondados (balões e pílulas), cores pastel, uma cor por **Fase de Kolb**, sempre a mesma em toda a tela;
- nada de mascote, animação chamativa ou som;
- as siglas das fases não aparecem para o aluno: a cor identifica a fase, e o nome completo aparece ao passar o mouse.

### Trilha de objetivos (topo)

A árvore inteira não cabe numa faixa, então o topo mostra **o nível em que o aluno está**:

- uma fileira de pílulas com os irmãos do objetivo atual, na ordem das fases, ligadas por setas;
- acima da fileira, em letra menor, o objetivo pai ("Viver a divisão de um todo em partes iguais") (no primeiro nível, o objetivo principal);
- subobjetivos criados durante a sessão (esclarecimento, reforço, alívio de carga) saem como galhos da pílula em que surgiram, acima ou abaixo da fileira;
- a pílula atual é maior e tem contorno forte; as cumpridas ganham um ✓; as puladas ficam esmaecidas com ↷; as futuras ficam claras;
- antes da intenção de aprendizagem a faixa mostra: "Sua trilha aparece quando você disser o que quer aprender."

A trilha é só leitura: clicar num objetivo não muda o objetivo atual.

### Chat (esquerda)

- Abre com a mensagem de boas-vindas que o Communicator grava no ambiente. O campo fica desabilitado até ela chegar.
- Como num app de mensagens, a fala do aluno fica à direita, em cinza, e a do tutor à esquerda, em balão colorido. Mensagens de papel `System` aparecem como do tutor.
- Enter envia, Shift+Enter quebra a linha. A mensagem do aluno aparece na hora; o campo fica desabilitado e três pontinhos com o tempo correndo ("pensando… 12 s") aparecem até chegar uma mensagem nova do tutor. Essa fala sai com "pensou por X s" embaixo.
- Se nenhuma resposta chegar em 90 s, os pontinhos viram um aviso e o campo volta a ser liberado. O tempo é configurável (variável de ambiente `TUTOR_RESPONSE_TIMEOUT`, em segundos), porque o LLM local pode ser lento.
- Texto simples. Markdown fica para quando os Facilitators produzirem algo que precise dele.

### Grafo de conhecimento (direita, em cima)

- Um nó por conceito, uma aresta por relação. Desenhado com `ui.echarts` em layout de forças; o aluno pode arrastar os nós.
- **Rótulo** curto: o texto antes dos dois-pontos ("numerador"); o rótulo completo aparece ao passar o mouse.
- **Tamanho** do nó pela importância.
- **Cor** pelo domínio, de cinza-claro (0) a verde (1). Conceitos com confiança baixa (abaixo de `CONFIDENCE_MIN`) ficam tracejados, para mostrar que o tutor ainda não sabe.
- Os conceitos e relações do objetivo atual ganham contorno na cor da fase dele, ligando o grafo à trilha.
- Conceitos com equívoco ativo ganham um pequeno ponto laranja.
- O tipo da relação aparece na aresta ao passar o mouse, com `_` trocado por espaço.
- Antes de o Tracker montar o grafo, o painel mostra: "O mapa do que você está aprendendo aparece aqui."

### Simulação (direita, embaixo)

Espaço reservado, com o título "Simulação" e o texto "Em breve". As setas e o campo do esboço ficam para quando a simulação existir.

### Sair

"Sair" encerra a sessão inteira. Não confundir com o pedido para encerrar o objetivo atual, que só pula um objetivo e fica fora da v1.

- Botão no canto, discreto. Abre uma confirmação: "Quer mesmo sair? A conversa não fica salva."
- Confirmando: a interface para os agentes (`Admin().stop_system()`), mostra uma tela final com o resumo (quantos objetivos foram cumpridos e quantos foram pulados) e desliga o servidor.
- Cancelando, nada muda.

## Organização do código

```
ui/
  app.py         # página NiceGUI e ponto de entrada: python -m ui.app
  session.py     # cria ambiente e agentes, sobe o MASPY numa thread, envia crenças, tira fotos do ambiente
  trail.py       # trail_from_tree: ObjectiveTree + id atual -> nível, pai e galhos
  graph_view.py  # graph_from_knowledge: KnowledgeGraph + objetivo atual -> opções do echarts
  style.css
tests/
  test_ui_trail.py
  test_ui_graph.py
```

Nova dependência em `requirements.txt`: `nicegui`.

## Perguntas em aberto

1. **A trilha mostra os objetivos futuros com o texto inteiro?** Mostrar dá noção do caminho, mas antecipa as perguntas das fases seguintes. Alternativa: as futuras aparecem só como pílulas vazias na cor da fase.
2. **O aluno vê o domínio no grafo?** Cor por domínio é o que deixa o grafo interessante, mas um aluno pode desanimar vendo tudo cinza no começo.
