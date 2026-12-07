"""Pedido de redação (`compose`) do Orchestrator ao Facilitator da fase.

O pedido é um valor imutável e hashável, para poder viajar como valor de um `Goal` do MASPY.
Ele leva só texto e ids: o Facilitator não consulta o ambiente.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from cognitive_environment.Message import Message
from cognitive_environment.ObjectiveTree import KolbPhase, Objective
from llm.config import RECENT_INTERVENTIONS
from llm.forms import ComposeKind

HISTORY_SIZE = 4
"""Quantas das últimas mensagens vão no pedido, para o Facilitator não se repetir."""


@dataclass(frozen=True)
class ComposeRequest:
    kind: ComposeKind
    phase: KolbPhase
    turn_id: int
    """Id da mensagem do aluno que abriu o turno (0 antes de qualquer mensagem do aluno)."""
    objective_id: str | None
    """Id estável do objetivo. Fica vazio enquanto os objetivos não têm id (KAN-9)."""
    objective: str
    concepts: tuple[tuple[str, str], ...]
    """(id, descrição) dos conceitos do objetivo."""
    relations: tuple[tuple[str, str], ...]
    """(id, descrição) das relações do objetivo."""
    focus: str | None
    """O equívoco ou a lacuna em foco, quando houver."""
    history: tuple[str, ...]
    recent: tuple[str, ...] = ()
    """As últimas falas do tutor, para o prompt e para a conferência de repetição."""

    def prompt_variables(self, *, correction: str | None = None, properties: str = "") -> dict[str, str]:
        return {
            "tipo": self.kind,
            "fase": self.phase,
            "objetivo": self.objective,
            "conceitos": _lines(label for _, label in self.concepts),
            "relacoes": _lines(label for _, label in self.relations),
            "foco": self.focus or "nenhum",
            "historico": _lines(self.history),
            "recentes": _lines(self.recent),
            "correcao": correction or "nenhuma",
            "propriedades": properties or "nenhuma",
        }


def _lines(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items) or "- nenhum"


def build_compose_request(
    kind: ComposeKind,
    objective: Objective | None,
    messages: Iterable[Message],
    *,
    focus: str | None = None,
    phase: KolbPhase | None = None,
) -> ComposeRequest:
    """Sem `objective` (kind `free`), a fase vem de `phase` e o pedido não leva objetivo."""
    messages = tuple(messages)
    student = [message.id for message in messages if message.role == "User"]
    return ComposeRequest(
        kind=kind,
        phase=phase or objective.kolb_phase,
        turn_id=student[-1] if student else 0,
        objective_id=getattr(objective, "id", None),
        objective=objective.description if objective else "nenhum",
        concepts=tuple((concept.id, concept.label) for concept in objective.target_concepts)
        if objective
        else (),
        relations=tuple(
            (
                relation.id,
                f"{relation.concept_a.label} {relation.type.replace('_', ' ')} {relation.concept_b.label}",
            )
            for relation in (objective.target_relations if objective else ())
        ),
        focus=focus,
        history=tuple(
            f"{'Aluno' if message.role == 'User' else 'Tutor'}: {message.content}"
            for message in messages[-HISTORY_SIZE:]
        ),
        recent=tuple(
            message.content for message in messages if message.role != "User"
        )[-RECENT_INTERVENTIONS:],
    )
