import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import maspy.agent
from maspy import Admin, Belief

from agents.Communicator import Communicator
from agents.Facilitator import FacilitatorCA, FacilitatorEA, FacilitatorEC, FacilitatorOR
from agents.Orchestrator import Orchestrator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import ENV_NAME, CognitiveEnvironment
from cognitive_environment.ObjectiveTree import Objective
from evaluation.student import SimulatedStudent, StudentProfile, Turn
from llm.LLMClient import LLMClient, LLMError

IDLE_WAIT = 0.02
"""Um agente ocioso só olha o ambiente a cada IDLE_WAIT; o padrão do MASPY leva 1 s por etapa."""


@dataclass
class TurnRecord:
    turn: int
    message_id: int
    student: str
    tutor: str | None
    misconception_resolved: bool
    objective_fulfilled: bool


@dataclass
class SessionResult:
    """O que a sessão mediu. O turno 0 é a intenção de aprendizagem e não conta nos limites."""

    profile: StudentProfile
    max_turns: int
    ended_by: str
    """`turn_limit`, `goals_met`, `no_reply` (o tutor não respondeu a tempo) ou `student_error`."""
    turns: list[TurnRecord] = field(default_factory=list)
    turns_to_resolution: int | None = None
    """Primeiro turno depois do qual um equívoco do aluno deixou de estar ativo."""
    turns_to_objective: int | None = None
    """Primeiro turno depois do qual um objetivo da árvore inicial estava cumprido."""


def percept_value(env: CognitiveEnvironment, name: str):
    return env._percept(name).values


def walk(objective) -> Iterator[Objective]:
    for child in objective.children:
        yield child
        yield from walk(child)


class TutorSystem:
    def __init__(self, llm: LLMClient, *, subject: str) -> None:
        Admin().reset_instance()
        self.env = CognitiveEnvironment(ENV_NAME, user_id="aluno_simulado")
        self.communicator = Communicator()
        tracker = Tracker(subject=subject, llm=llm)
        orchestrator = Orchestrator(subject=subject, llm=llm)
        facilitators = [cls(llm) for cls in (FacilitatorEC, FacilitatorOR, FacilitatorCA, FacilitatorEA)]
        self.agents = [self.communicator, tracker, orchestrator, *facilitators]
        Admin().connect_to([self.communicator, tracker, orchestrator], self.env)
        Admin().start_agents(self.agents)
        Admin().start_event.set()

    def say(self, text: str) -> None:
        self.communicator.add(Belief("Message_received", text))

    def messages(self):
        return percept_value(self.env, "messages")

    def tutor_lines(self) -> list[str]:
        return [m.content for m in self.messages() if m.role == "System"]

    def student_ids(self) -> list[int]:
        return [m.id for m in self.messages() if m.role == "User"]

    def conversation(self) -> list[Turn]:
        return [Turn("Tutor" if m.role == "System" else "Aluno", m.content) for m in self.messages()]

    def misconception_resolved(self) -> bool:
        return any(not m.active for m in percept_value(self.env, "misconceptions"))

    def objective_fulfilled(self) -> bool:
        tree = percept_value(self.env, "objective_tree")
        return any(o.kind == "normal" and o.status == "fulfilled" for o in walk(tree))

    def wait_until(self, condition, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.02)
        return False

    def stop(self) -> None:
        Admin().stop_agents(self.agents)


def run_session(
    profile: StudentProfile,
    *,
    tutor_llm: LLMClient,
    student_llm: LLMClient,
    max_turns: int,
    reply_timeout: float = 120.0,
    stop_when_done: bool = True,
) -> SessionResult:
    """Conversa com o tutor inteiro, sem ninguém digitando, até o limite de turnos.

    Com `stop_when_done`, a sessão acaba quando o equívoco foi resolvido e um objetivo cumprido.
    """
    student = SimulatedStudent(student_llm, profile)
    original_idle_wait = maspy.agent.IDLE_WAIT
    maspy.agent.IDLE_WAIT = IDLE_WAIT
    system = TutorSystem(tutor_llm, subject=profile.subject)
    result = SessionResult(profile, max_turns, ended_by="turn_limit")
    try:
        for turn in range(max_turns + 1):
            try:
                last_message = (system.student_ids() or [0])[-1]
                text = student.reply(system.conversation() if turn else [], message_id=last_message)
            except LLMError:
                result.ended_by = "student_error"
                break
            heard = len(system.tutor_lines())
            system.say(text)
            if not system.wait_until(lambda: len(system.tutor_lines()) > heard, reply_timeout):
                result.ended_by = "no_reply"
                break
            lines = system.tutor_lines()
            record = TurnRecord(
                turn=turn,
                message_id=system.student_ids()[-1],
                student=text,
                tutor=lines[-1],
                misconception_resolved=system.misconception_resolved(),
                objective_fulfilled=system.objective_fulfilled(),
            )
            result.turns.append(record)
            if turn:
                if record.misconception_resolved and result.turns_to_resolution is None:
                    result.turns_to_resolution = turn
                if record.objective_fulfilled and result.turns_to_objective is None:
                    result.turns_to_objective = turn
            if stop_when_done and result.turns_to_resolution and result.turns_to_objective:
                result.ended_by = "goals_met"
                break
    finally:
        system.stop()
        maspy.agent.IDLE_WAIT = original_idle_wait
    return result
