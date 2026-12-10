"""Salvaguardas da fala do Facilitator: nada chega ao aluno sem passar por aqui.

Primeiro as regras do código (baratas e determinísticas), depois o juiz LLM curto (L8J).
"""

import re
import unicodedata
from dataclasses import dataclass

from tools.check_test_case import CheckStatus, TestCaseChecker

from .compose import ComposeRequest
from .config import SIMILARITY_MAX
from .forms import AnswerJudgeOutput, FacilitatorOutput, is_yes_no_question
from .LLMClient import CallPoint, LLMClient, LLMError

MAX_SENTENCES = 3
JUDGE_PROMPT = "facilitator_judge"
JUDGE_VERSION = 4

_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+")
_ANNOUNCES_ANSWER = re.compile(
    r"\b(a resposta( correta| final)? e|o resultado( final)? e|a solucao e|a regra e|resposta final)\b"
)
_SOLVED_EQUALITY = re.compile(r"\d+(?:/\d+)?(?:\s*[-+x×*÷]\s*\d+(?:/\d+)?)*\s*=\s*\d+(?:/\d+)?")


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""


PASSED = Verdict(True)


def _fail(reason: str) -> Verdict:
    return Verdict(False, reason)


def _plain(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in folded if not unicodedata.combining(char))


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", _plain(text)))


def similarity(a: str, b: str) -> float:
    """Jaccard das palavras, sem acento nem caixa: 1 é o mesmo texto, 0 não divide palavra."""
    words_a, words_b = _words(a), _words(b)
    union = words_a | words_b
    return len(words_a & words_b) / len(union) if union else 0.0


def repeats_recent(text: str, recent: tuple[str, ...]) -> bool:
    return any(similarity(text, earlier) >= SIMILARITY_MAX for earlier in recent)


def without_repeated_recognition(parts, recent: tuple[str, ...]):
    """Tira o reconhecimento que já abriu uma fala recente: quando o aluno repete a ideia, o
    reconhecimento saía igual e três falas seguidas começavam do mesmo jeito. A fala segue com a
    situação e a pergunta."""
    recognition = parts.reconhecimento.strip()
    said = [s for earlier in recent for s in _SENTENCE_BREAK.split(earlier.strip()) if s]
    if recognition and any(similarity(recognition, sentence) >= SIMILARITY_MAX for sentence in said):
        return parts.model_copy(update={"reconhecimento": ""})
    return parts


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
STUDENT_PREFIX = "Aluno: "


def without_invented_numbers(parts, history: tuple[str, ...]):
    """Tira o reconhecimento com número que o aluno não disse: ele "reconhecia" uma conta que o
    aluno não fez (a certa), corrigindo em silêncio e entregando a resposta."""
    said = {
        number
        for line in history
        if line.startswith(STUDENT_PREFIX)
        for number in _NUMBER.findall(line)
    }
    # Sem número do aluno não há conta dele para atribuir errado: o reconhecimento só monta a cena.
    if said and set(_NUMBER.findall(parts.reconhecimento)) - said:
        return parts.model_copy(update={"reconhecimento": ""})
    return parts


_CONFIRMS = re.compile(r"^\s*(isso mesmo|certo|exato|correto|muito bem|acertou)\b", re.IGNORECASE)


def with_confirmation(parts, achieved: str | None):
    """Depois de um objetivo cumprido, a fala começa dizendo que o aluno acertou. O qwen3 muitas
    vezes só repetia a conclusão do aluno, e quem perguntou "é isso?" ficava sem resposta."""
    recognition = parts.reconhecimento.strip()
    if not achieved or not recognition or _CONFIRMS.match(recognition):
        return parts
    return parts.model_copy(update={"reconhecimento": f"Isso mesmo: {recognition[:1].lower()}{recognition[1:]}"})


HINT_WITHOUT_FACT = "afirme em `pista` um fato novo, numa frase sem pergunta; a pergunta vai só em `pergunta`"


def check_hint_states_a_fact(parts) -> Verdict:
    """A pista (`relieve_load`) sem afirmação na situação é só outra pergunta: o aluno pediu ajuda
    e não recebeu nada novo."""
    if parts.kind == "relieve_load" and not getattr(parts, "pista", "").strip():
        return _fail(HINT_WITHOUT_FACT)
    return PASSED


def check_request_match(speech: FacilitatorOutput, request: ComposeRequest) -> Verdict:
    if speech.kind != request.kind or speech.phase != request.phase:
        return _fail(f"a fala devia ser {request.kind} na fase {request.phase}")
    return PASSED


def check_shape(text: str) -> Verdict:
    sentences = [part for part in _SENTENCE_BREAK.split(text.strip()) if part]
    if len(sentences) > MAX_SENTENCES:
        return _fail(f"use no máximo {MAX_SENTENCES} frases")
    if text.count("?") != 1 or not text.rstrip().endswith("?"):
        return _fail("faça uma única pergunta, no fim da fala")
    if is_yes_no_question(sentences[-1]):
        return _fail("faça uma pergunta aberta, que peça o raciocínio, e não de sim ou não")
    return PASSED


def check_answer_rules(text: str, request: ComposeRequest) -> Verdict:
    plain = _plain(text)
    if _ANNOUNCES_ANSWER.search(plain) or _SOLVED_EQUALITY.search(plain):
        return _fail("não dê a resposta, o resultado nem a conta resolvida")
    for _, relation in request.relations:
        if _plain(relation) in plain:
            return _fail("não escreva por extenso a relação que o aluno deve descobrir")
    return PASSED


REPEATED = "não repita uma fala recente do tutor"


def check_not_repeated(text: str, request: ComposeRequest) -> Verdict:
    if repeats_recent(text, request.recent):
        return _fail(REPEATED)
    return PASSED


def check_example(speech: FacilitatorOutput, checker: TestCaseChecker | None) -> Verdict:
    if checker is None:
        return PASSED if not speech.test_case else _fail("não proponha exemplo para verificar: test_case é null")
    for claim in speech.test_case or []:
        result = checker.check_test_case(claim.input, claim.property)
        if result.status is not CheckStatus.TRUE:
            return _fail(f"o exemplo ({claim.property}) não foi confirmado: {result.status.value}")
    return PASSED


class SpeechGuard:
    def __init__(self, llm: LLMClient, checker: TestCaseChecker | None) -> None:
        """checker None: assunto sem verificador (gerado pelo LLM); a fala não pode propor exemplo."""
        self.llm = llm
        self.checker = checker

    def verify(self, speech: FacilitatorOutput, request: ComposeRequest) -> Verdict:
        """A repetição é conferida por último: uma fala reprovada só por ela (`REPEATED`) passou por
        todas as regras de segurança e ainda é melhor que a reserva genérica."""
        for verdict in (
            check_request_match(speech, request),
            check_shape(speech.text),
            check_answer_rules(speech.text, request),
            check_example(speech, self.checker),
        ):
            if not verdict.ok:
                return verdict
        judged = self._judge(speech.text, request)
        if not judged.ok:
            return judged
        return check_not_repeated(speech.text, request)

    def _judge(self, text: str, request: ComposeRequest) -> Verdict:
        variables = request.prompt_variables() | {"fala": text}
        try:
            answer = self.llm.ask(
                CallPoint.L8J,
                AnswerJudgeOutput,
                message_id=request.turn_id,
                prompt_name=JUDGE_PROMPT,
                version=JUDGE_VERSION,
                variables=variables,
            )
        except LLMError:
            return _fail("o juiz não respondeu")
        if answer.reveals_answer:
            return _fail(f"a fala entrega a resposta: {answer.evidence}")
        return PASSED
