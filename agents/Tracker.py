from maspy import *

from cognitive_environment.CognitiveEnvironment import ENV_NAME
from cognitive_environment.Message import MessageType
from cognitive_environment.assessment import behavior_load, cognitive_load
from cognitive_environment.constants import BEHAVIOR_WINDOW
from cognitive_environment.mock_data import load_mock
from llm.LLMClient import CallPoint, LLMClient, LLMError
from llm.config import LLM_GENERATES_SUBJECT
from llm.forms import NEW_MISCONCEPTION, KnowledgeGraphOutput, checklist_score, tracker_form

TRACKER_PROMPT = "tracker"
TRACKER_PROMPT_VERSION = 4
KNOWLEDGE_GRAPH_PROMPT = "knowledge_graph"
KNOWLEDGE_GRAPH_PROMPT_VERSION = 1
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
        generate_subject: bool = LLM_GENERATES_SUBJECT,
    ) -> None:
        # Um por vez: carga e equívocos entram antes da evidência que dispara o julgamento.
        super().__init__(agent_name, max_intentions=1)
        self.llm = llm
        self.add(Belief("subject", subject, adds_event=False))
        self.add(Belief("reflection_samples", 0, adds_event=False))
        if generate_subject:
            self.add(Belief("generate_subject", adds_event=False))

    @pl(gain, Belief("learning_intent", Any, ENV_NAME))
    def start_knowledge_graph(self, src, learning_intent) -> None:
        self.add(Goal("build_knowledge_graph", learning_intent))

    @pl(gain, Goal("build_knowledge_graph", Any), Belief("generate_subject"))
    def generate_knowledge_graph(self, src, learning_intent) -> None:
        try:
            output = self.llm.ask(
                CallPoint.L1,
                KnowledgeGraphOutput,
                message_id=0,
                prompt_name=KNOWLEDGE_GRAPH_PROMPT,
                version=KNOWLEDGE_GRAPH_PROMPT_VERSION,
                variables={"intencao": learning_intent},
            )
        except LLMError as error:
            raise ActionFailed(str(error)) from error
        self.loadKnowledgeGraph(output.model_dump(), "llm")

    @pl(gain, Goal("build_knowledge_graph", Any), Belief("subject", Any))
    def load_subject_knowledge_graph(self, src, learning_intent, subject) -> None:
        self.loadKnowledgeGraph(load_mock(subject, "knowledge_graph"))

    @pl(failure, Goal("build_knowledge_graph", Any), Belief("subject", Any))
    def knowledge_graph_failed(self, src, learning_intent, subject) -> None:
        # O grafo de outro assunto levaria o aluno a uma trilha que ele não pediu:
        # o Orchestrator avisa o aluno e a próxima mensagem vira a nova intenção.
        self.print("L1 falhou: sem grafo; o aluno vai dizer o assunto de novo.")
        self.send("Orchestrator", achieve, Goal("restart_subject"))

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

        self.add(
            Goal(
                "record_reflection",
                (message_id, checklist_score(output.reflection_signals)),
            )
        )
        for hit in output.misconceptions:
            self.add(
                Goal(
                    "record_misconception",
                    (
                        message_id,
                        output.message_type.value,
                        hit.misconception_id,
                        hit.description,
                        tuple(hit.concept_ids),
                        tuple(hit.relation_ids),
                    ),
                )
            )
        # A carga é registrada antes da evidência: o Orchestrator decide pela evidência e já
        # precisa ver a carga desta mensagem (dúvida clara → o CA explica).
        self.add(
            Goal(
                "record_cognitive_load",
                (
                    message_id,
                    checklist_score(output.load_signals),
                    output.message_type.value,
                    any(hit.misconception_id != NEW_MISCONCEPTION for hit in output.misconceptions),
                    output.load_signals.c1.marked,
                    (tuple(output.concept_ids), tuple(output.relation_ids)),
                ),
            )
        )

    @pl(failure, Goal("interpret_message", Any))
    def message_not_interpreted(self, src, message_id) -> None:
        self.print(
            f"Mensagem {message_id} sem interpretação: o LLM não devolveu uma saída válida. "
            "Segue como resposta sem conceitos, para o juiz avaliar e o tutor não ficar mudo."
        )
        self.add(Goal("record_evidence", (message_id, "Answer", (), ())))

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

    # Pedido de exemplo ou de ajuda não afirma nada: um "equívoco" ali é falso ("pode explicar com
    # um exemplo? tipo 10% de 100"). Resposta e pergunta ("3/4 é maior porque 4 > 2?") afirmam.
    # Estes planos vêm antes: o MASPY executa o primeiro aplicável.
    @pl(gain, Goal("record_misconception", (Any, "Request_example", Any, Any, Any, Any)))
    def ignore_misconception_in_example_request(self, src, hit) -> None:
        self.ignore_misconception(hit)

    @pl(gain, Goal("record_misconception", (Any, "Request_help", Any, Any, Any, Any)))
    def ignore_misconception_in_help_request(self, src, hit) -> None:
        self.ignore_misconception(hit)

    def ignore_misconception(self, hit) -> None:
        self.print(f"Mensagem {hit[0]} é {hit[1]}, não afirma nada: equívoco não registrado ({hit[3]}).")

    # A ordem importa: o MASPY tenta os planos na ordem de declaração e o "new" precisa vir antes.
    @pl(
        gain,
        Goal("record_misconception", (Any, Any, NEW_MISCONCEPTION, Any, Any, Any)),
        Belief("knowledge_graph", Any, ENV_NAME),
    )
    def record_new_misconception(self, src, hit, graph) -> None:
        message_id, _, _, description, concept_ids, relation_ids = hit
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
        Goal("record_misconception", (Any, Any, Any, Any, Any, Any)),
        Belief("misconceptions", Any, ENV_NAME),
    )
    def record_recurring_misconception(self, src, hit, misconceptions) -> None:
        message_id, _, recurring_id, *_ = hit
        known = {misconception_id(i): item for i, item in enumerate(misconceptions)}
        if recurring_id not in known:
            raise ActionFailed(f"Equívoco desconhecido: {recurring_id}.")
        self.reinforceMisconception(known[recurring_id], message_id)

    @pl(failure, Goal("record_misconception", (Any, Any, Any, Any, Any, Any)))
    def misconception_not_recorded(self, src, hit) -> None:
        self.print(f"Equívoco da mensagem {hit[0]} não registrado: {hit[2]}.")

    @pl(
        gain,
        Goal("record_cognitive_load", (Any, Any, Any, Any, Any, Any)),
        [
            Belief("messages", Any, ENV_NAME),
            Belief("evidences", Any, ENV_NAME),
            Belief("insistance_counter", Any, ENV_NAME),
            Belief("offtopic_counter", Any, ENV_NAME),
        ],
    )
    def record_cognitive_load(self, src, load, messages, evidences, insistance, offtopic) -> None:
        message_id, text_load, message_type, reappeared, doubt, targets = load
        message = next(m for m in messages if m.id == message_id)
        earlier = [e for e in evidences if e.message.id < message_id][-BEHAVIOR_WINDOW:]
        asked_for_help = [e.type for e in earlier].count(MessageType.REQUEST_HELP) + (
            message_type == MessageType.REQUEST_HELP.value
        )
        behavior = behavior_load(
            insistance=insistance,
            offtopic=offtopic,
            help_requests=asked_for_help,
            window=BEHAVIOR_WINDOW,
            length=len(message.content),
            previous_lengths=[len(e.message.content) for e in earlier],
            misconception_reappeared=reappeared,
        )
        self.updateCognitiveProfile(cognitive_load=cognitive_load(text_load, behavior, doubt=doubt))
        self.add(Goal("record_evidence", (message_id, message_type, *targets)))

    @pl(failure, Goal("record_cognitive_load", (Any, Any, Any, Any, Any, Any)))
    def cognitive_load_not_recorded(self, src, load) -> None:
        self.print(f"Carga cognitiva da mensagem {load[0]} não registrada.")
        message_id, _, message_type, _, _, targets = load
        self.add(Goal("record_evidence", (message_id, message_type, *targets)))

    @pl(
        gain,
        Goal("record_reflection", (Any, Any)),
        [Belief("metacognitive_profile", Any, ENV_NAME), Belief("reflection_samples", Any)],
    )
    def record_reflection(self, src, reflection, profile, samples) -> None:
        _, depth = reflection
        average = profile.reflection_depth_avg + (depth - profile.reflection_depth_avg) / (samples + 1)
        self.updateMetacognitiveProfile(reflection_depth_avg=average)
        self.rm(Belief("reflection_samples", samples))
        self.add(Belief("reflection_samples", samples + 1, adds_event=False))

    @pl(failure, Goal("record_reflection", (Any, Any)))
    def reflection_not_recorded(self, src, reflection) -> None:
        self.print(f"Reflexão da mensagem {reflection[0]} não registrada.")
