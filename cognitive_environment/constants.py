"""Constantes do tutor. Sugestões iniciais, a calibrar depois.

Mesmos nomes e valores da tabela de constantes do diagrama de atividades
(Lucid, "Kolb-MAS-BDI", página Atividade).
"""

# Relevância para o objetivo
RELEVANCE_LIMIAR = 0.5
"""Relevância mínima para a mensagem contar como no assunto."""

RELEVANCE_CONFIDENCE_FLOOR = 0.5
"""Peso mínimo de um conceito com confiança 0 na fórmula da relevância."""

# Lacuna
CONFIDENCE_MIN = 0.6
"""Confiança mínima para um conceito ou relação entrar na Lacuna."""

# Contadores
OFFTOPIC_N = 2
"""Mensagens fora do assunto seguidas antes de decompor."""

INSISTANCE_THRESHOLD = 2
"""Tentativas no assunto, na mesma fase, antes de decompor."""

MAX_ATTEMPTS_PER_OBJECTIVE = 3
"""Respostas no assunto sem cumprir o mesmo objetivo antes de decompor pela lacuna (reforço).
Antes disso: a 1ª insiste e a 2ª (INSISTANCE_THRESHOLD) recebe uma pista do CA. Sem lacuna,
uma pergunta de confirmação; num objetivo já decomposto ou já confirmado, segue para a próxima fase."""

# Perfil cognitivo
COGNITIVE_LOAD_LIMIAR = 0.6
"""Carga cognitiva que dispara o Subobjetivo de alívio de carga."""

DOUBT_LOAD = 0.8
"""Carga mínima quando o aluno mostra dúvida clara ("não entendi", "o que é numerador?"):
acima do limiar, para o CA explicar logo de forma simples."""

LOAD_ALPHA = 0.5
"""Peso da carga do texto na carga final: α × texto + (1 − α) × comportamento."""

BEHAVIOR_WINDOW = 3
"""Mensagens interpretadas, antes da atual, que entram nos sinais de pedido de ajuda e de tamanho."""

SHORTENING_RATIO = 0.5
"""A mensagem está ficando curta quando tem no máximo esta fração do tamanho médio das anteriores."""

# Árvore de objetivos
OPERATION_DEPTH = 3
"""Profundidade normal de trabalho da árvore."""

MAX_DEPTH = 4
"""Profundidade máxima (Subobjetivos de reforço)."""

# LLM
LLM_ROUNDS = 1
"""Rodadas de interpretação do Tracker por mensagem (3 só no experimento de concordância)."""

# Domínio e confiança
MASTERY_ALPHA = 0.3
"""Objetivo cumprido: mastery += α × (1 − mastery). Aplica o Orchestrator."""

MASTERY_BETA = 0.3
"""Equívoco detectado: mastery −= β × mastery. Aplica o Tracker."""

CONFIDENCE_GAMMA = 0.3
"""Cada evidência: confidence += γ × (1 − confidence). Começa em 0 e nunca desce."""
