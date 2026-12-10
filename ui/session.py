"""A sessão do tutor: ambiente e agentes MASPY rodando numa thread ao lado da interface.

O Admin do MASPY é singleton e start_system() bloqueia, então há uma sessão por
processo. A interface só adiciona crenças no Communicator e lê o ambiente.
A única exceção é Sair, que para os agentes pelo Admin.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import Lock, Thread
from typing import Any

from maspy import Admin, Belief, Percept

from agents.Communicator import Communicator
from agents.Facilitator import FacilitatorCA, FacilitatorEA, FacilitatorEC, FacilitatorOR
from agents.Orchestrator import Orchestrator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import CognitiveEnvironment
from cognitive_environment.KnowledgeGraph import KnowledgeGraph
from cognitive_environment.Misconception import Misconception
from cognitive_environment.ObjectiveTree import Objective, ObjectiveTree
from llm.LLMClient import LLMClient

from .trail import find_objective


@dataclass(frozen=True)
class ChatLine:
    id: int
    text: str
    from_student: bool
    """Papel User; os demais (System incluído) aparecem como fala do tutor."""


@dataclass(frozen=True)
class Snapshot:
    """O que a interface mostra, lido do ambiente.

    Não é uma foto: árvore e grafo são os objetos vivos do ambiente, que a thread
    do MASPY pode mudar enquanto a interface os percorre.
    """
    messages: tuple[ChatLine, ...]
    tree: ObjectiveTree
    current_goal_id: str | None
    graph: KnowledgeGraph
    misconceptions: tuple[Misconception, ...]

    @property
    def current_goal(self) -> Objective | None:
        return find_objective(self.tree, self.current_goal_id)


@dataclass(frozen=True)
class Summary:
    fulfilled: int
    skipped: int


class TutorSession:
    def __init__(
        self, llm: LLMClient, subject: str = "fracoes", user_id: str = "aluno"
    ) -> None:
        self.admin = Admin()
        self.env = CognitiveEnvironment(user_id=user_id)
        self.communicator = Communicator()
        in_environment = [
            self.communicator,
            Tracker(subject=subject, llm=llm),
            Orchestrator(subject=subject, llm=llm),
        ]
        facilitators = [
            cls(llm, subject=subject)
            for cls in (FacilitatorEC, FacilitatorOR, FacilitatorCA, FacilitatorEA)
        ]
        self._agents = [*in_environment, *facilitators]
        self.admin.connect_to(in_environment, self.env)
        self._lock = Lock()
        self._ui_started = False
        self._summary: Summary | None = None
        self._thread: Thread | None = None

    def start(self) -> None:
        """Sobe o MASPY numa thread própria (start_system bloqueia)."""
        self._thread = Thread(target=self.admin.start_system, name="maspy", daemon=True)
        self._thread.start()

    def ui_started(self) -> None:
        """Página aberta. Só a primeira abertura conta: outra aba mostra a mesma conversa."""
        with self._lock:
            if self._ui_started:
                return
            self._ui_started = True
        self.communicator.add(Belief("UI_started"))

    def send(self, text: str) -> None:
        self.communicator.add(Belief("Message_received", text))

    def skip(self) -> None:
        """Pula o Objetivo atual. Sem Objetivo atual, o Orchestrator ignora o pedido."""
        self.communicator.add(Belief("Finish_requested"))

    def _value(self, name: str, default: Any = None) -> Any:
        percept = self.env.get(Percept(name), ck_values=False)
        return default if percept is None else percept.values

    def snapshot(self) -> Snapshot:
        messages = tuple(
            ChatLine(m.id, m.content, m.role == "User") for m in list(self._value("messages", []))
        )
        return Snapshot(
            messages=messages,
            tree=self._value("objective_tree"),
            current_goal_id=self._value("current_goal_id"),
            graph=self._value("knowledge_graph"),
            misconceptions=tuple(self._value("misconceptions", [])),
        )

    @property
    def stopped(self) -> bool:
        return self._summary is not None

    def stop(self) -> Summary:
        """Para os agentes e conta os Objetivos cumpridos e pulados. Chamar de novo não faz nada."""
        with self._lock:
            if self._summary is not None:
                return self._summary
            if self.admin.start_time is not None:
                self.admin.stop_system()
            else:
                self.admin.stop_agents(self._agents)
            self._summary = summarize(self._value("objective_tree"))
            return self._summary


def summarize(tree: ObjectiveTree) -> Summary:
    statuses = [objective.status for objective in _walk(tree.children)]
    return Summary(fulfilled=statuses.count("fulfilled"), skipped=statuses.count("skipped"))


def _walk(objectives):
    for objective in objectives:
        yield objective
        yield from _walk(objective.children)
