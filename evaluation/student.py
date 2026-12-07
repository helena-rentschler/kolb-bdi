from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from llm.forms import StudentMessageOutput
from llm.LLMClient import CallPoint, LLMClient

STUDENT_PROMPT = "simulated_student"
STUDENT_PROMPT_VERSION = 1


class StudentStyle(str, Enum):
    CONFIDENT_WRONG = "confident_wrong"
    INSECURE = "insecure"
    OFF_TOPIC = "off_topic"


STYLE_DESCRIPTIONS = {
    StudentStyle.CONFIDENT_WRONG: (
        "Confiante e errado: afirma a sua ideia com segurança, não pede ajuda e só cede diante de um exemplo concreto."
    ),
    StudentStyle.INSECURE: (
        "Inseguro: responde com hesitação, diz que não tem certeza e pergunta se está certo antes de se comprometer."
    ),
    StudentStyle.OFF_TOPIC: (
        "Sai do assunto: de vez em quando comenta algo que não tem ligação com o assunto (o recreio, um jogo), "
        "mas volta ao assunto se o tutor o trouxer de volta."
    ),
}


@dataclass(frozen=True)
class StudentProfile:
    """O aluno simulado: o assunto da sessão, o que ele pede, o equívoco plantado e o jeito de falar."""

    subject: str
    intent: str
    misconception: str
    style: StudentStyle


@dataclass(frozen=True)
class Turn:
    """Uma fala da conversa: `role` é "Tutor" ou "Aluno"."""

    role: str
    text: str


class SimulatedStudent:
    """Escreve a próxima mensagem do aluno com o LLM. A primeira fala é sempre a intenção de aprendizagem."""

    def __init__(self, llm: LLMClient, profile: StudentProfile) -> None:
        self.llm = llm
        self.profile = profile

    def reply(self, history: Sequence[Turn], *, message_id: int) -> str:
        """Levanta `LLMError` se o modelo não devolver uma saída válida."""
        if not history:
            return self.profile.intent
        output = self.llm.ask(
            CallPoint.SIM,
            StudentMessageOutput,
            message_id=message_id,
            prompt_name=STUDENT_PROMPT,
            version=STUDENT_PROMPT_VERSION,
            variables={
                "assunto": self.profile.subject,
                "equivoco": self.profile.misconception,
                "estilo": STYLE_DESCRIPTIONS[self.profile.style],
                "historico": "\n".join(f"{turn.role}: {turn.text}" for turn in history),
            },
        )
        return output.text

