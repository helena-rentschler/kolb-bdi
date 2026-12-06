from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.forms import NEW_MISCONCEPTION, tracker_form

TRACKER_PROMPT = "tracker"
TRACKER_PROMPT_VERSION = 1
HISTORY_SIZE = 3


def misconception_id(index: int) -> str:
    return f"m{index + 1}"


class Tracker(Agent):
    """Interpreta as mensagens do aluno e mantém o grafo de conhecimento."""

    def __init__(
        self,
        agent_name: str = "Tracker",
        subject: str = "fracoes",
        *,
        llm: LLMClient,
    ) -> None:
        # Um por vez: os equívocos precisam estar registrados antes da evidência que dispara o julgamento.
        super().__init__(agent_name, max_intentions=1)
        self.llm = llm
        self.add(Belief("subject", subject, adds_event=False))

    @pl(gain, Belief("learning_intent", Any, ENV_NAME), Belief("subject", Any))
    def start_knowledge_graph(self, src, learning_intent, subject) -> None:
        # Por enquanto o grafo vem mockado em data/. Depois: L1, gerado pelo LLM
        # a partir de learning_intent.
        self.loadKnowledgeGraph(load_mock(subject, "knowledge_graph"))

    @pl(
        gain,
        Goal("interpret_message", Any),
        [
            Belief("knowledge_graph", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
            Belief("current_goal", Any, ENV_NAME),
        ],
    )
    def interpret_message_of_current_objective(
        self, src, message_id, graph, misconceptions, messages, objective
    ) -> None:
        self._interpret(message_id, graph, misconceptions, messages, objective.description)

    @pl(
        gain,
        Goal("interpret_message", Any),
        [
            Belief("knowledge_graph", Any, ENV_NAME),
            Belief("misconceptions", Any, ENV_NAME),
            Belief("messages", Any, ENV_NAME),
            ~Belief("current_goal", Any, ENV_NAME),
        ],
    )
    def interpret_message_without_objective(
        self, src, message_id, graph, misconceptions, messages
    ) -> None:
        self._interpret(message_id, graph, misconceptions, messages, "ainda não há")

    def _interpret(self, message_id, graph, misconceptions, messages, objective: str) -> None:
        message = next(m for m in messages if m.id == message_id)
        active = {
            misconception_id(index): item
            for index, item in enumerate(misconceptions)
            if item.active
        }
        history = [m for m in messages if m.id < message_id][-HISTORY_SIZE:]
        form = tracker_form(
            message.content,
            concept_ids=[c.id for c in graph.concepts],
            relation_ids=[r.id for r in graph.relations],
            active_misconception_ids=active,
        )
        variables = {
            "mensagem": message.content,
            "objetivo": objective,
            "conceitos": "\n".join(f"- {c.id}: {c.label}" for c in graph.concepts),
            "relacoes": "\n".join(
                f"- {r.id}: {r.concept_a.label} {r.type} {r.concept_b.label}"
                for r in graph.relations
            ),
            "equivocios": "\n".join(f"- {key}: {item.description}" for key, item in active.items())
            or "nenhum",
            "historico": "\n".join(f"- {m.role}: {m.content}" for m in history) or "nenhuma",
        }
        try:
            output = self.llm.ask(
                CallPoint.L3,
                form,
                message_id=message_id,
                prompt_name=TRACKER_PROMPT,
                version=TRACKER_PROMPT_VERSION,
                variables=variables,
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error

        for hit in output.misconceptions:
            self.add(
                Goal(
                    "record_misconception",
                    (
                        message_id,
                        hit.misconception_id,
                        hit.description,
                        tuple(hit.concept_ids),
                        tuple(hit.relation_ids),
                    ),
                )
            )
        self.add(
            Goal(
                "record_evidence",
                (
                    message_id,
                    output.message_type.value,
                    tuple(output.concept_ids),
                    tuple(output.relation_ids),
                ),
            )
        )

    @pl(failure, Goal("interpret_message", Any))
    def message_not_interpreted(self, src, message_id) -> None:
        self.print(f"Mensagem {message_id} sem interpretação: o LLM não devolveu uma saída válida.")

    @pl(gain, Goal("record_evidence", (Any, Any, Any, Any)), Belief("messages", Any, ENV_NAME))
    def record_evidence(self, src, evidence, messages) -> None:
        message_id, message_type, concept_ids, relation_ids = evidence
        message = next(m for m in messages if m.id == message_id)
        self.createEvidence(
            {
                "description": message.content,
                "type": message_type,
                "message": message_id,
                "target_concepts": concept_ids,
                "target_relations": relation_ids,
            }
        )

    # A ordem importa: o MASPY tenta os planos na ordem de declaração e o "new" precisa vir antes.
    @pl(
        gain,
        Goal("record_misconception", (Any, NEW_MISCONCEPTION, Any, Any, Any)),
        Belief("knowledge_graph", Any, ENV_NAME),
    )
    def record_new_misconception(self, src, hit, graph) -> None:
        message_id, _, description, concept_ids, relation_ids = hit
        targets = [graph.get_concept(i) for i in concept_ids] + [
            graph.get_relation(i) for i in relation_ids
        ]
        self.createMisconception(
            {
                "description": description,
                "importance": sum(t.importance for t in targets) / len(targets),
                "messages": [message_id],
                "target_concepts": concept_ids,
                "target_relations": relation_ids,
            }
        )

    @pl(
        gain,
        Goal("record_misconception", (Any, Any, Any, Any, Any)),
        Belief("misconceptions", Any, ENV_NAME),
    )
    def record_recurring_misconception(self, src, hit, misconceptions) -> None:
        message_id, recurring_id, *_ = hit
        known = {misconception_id(i): item for i, item in enumerate(misconceptions)}
        if recurring_id not in known:
            raise ActionFailed(f"Equívoco desconhecido: {recurring_id}.")
        self.reinforceMisconception(known[recurring_id], message_id)

    @pl(failure, Goal("record_misconception", (Any, Any, Any, Any, Any)))
    def misconception_not_recorded(self, src, hit) -> None:
        self.print(f"Equívoco da mensagem {hit[0]} não registrado: {hit[1]}.")
