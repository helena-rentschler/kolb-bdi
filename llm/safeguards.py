"""Salvaguardas da fala do Facilitator: nada chega ao aluno sem passar por aqui.

Primeiro as regras do código (baratas e determinísticas), depois o juiz LLM curto (L8J).
"""

import re
import unicodedata
from dataclasses import dataclass

from tools.check_test_case import CheckStatus, TestCaseChecker

from .compose import ComposeRequest
from .config import SIMILARITY_MAX
from .forms import AnswerJudgeOutput, FacilitatorOutput
from .LLMClient import CallPoint, LLMClient, LLMError

MAX_SENTENCES = 3
JUDGE_PROMPT = "facilitator_judge"
JUDGE_VERSION = 1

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
    return PASSED


def check_answer_rules(text: str, request: ComposeRequest) -> Verdict:
    plain = _plain(text)
    if _ANNOUNCES_ANSWER.search(plain) or _SOLVED_EQUALITY.search(plain):
        return _fail("não dê a resposta, o resultado nem a conta resolvida")
    for _, relation in request.relations:
        if _plain(relation) in plain:
            return _fail("não escreva por extenso a relação que o aluno deve descobrir")
    return PASSED


def check_not_repeated(text: str, request: ComposeRequest) -> Verdict:
    if repeats_recent(text, request.recent):
        return _fail("não repita uma fala recente do tutor")
    return PASSED


def check_example(speech: FacilitatorOutput, checker: TestCaseChecker) -> Verdict:
    for claim in speech.test_case or []:
        result = checker.check_test_case(claim.input, claim.property)
        if result.status is not CheckStatus.TRUE:
            return _fail(f"o exemplo ({claim.property}) não foi confirmado: {result.status.value}")
    return PASSED


class SpeechGuard:
    def __init__(self, llm: LLMClient, checker: TestCaseChecker) -> None:
        self.llm = llm
        self.checker = checker

    def verify(self, speech: FacilitatorOutput, request: ComposeRequest) -> Verdict:
        for verdict in (
            check_request_match(speech, request),
            check_shape(speech.text),
            check_answer_rules(speech.text, request),
            check_not_repeated(speech.text, request),
            check_example(speech, self.checker),
        ):
            if not verdict.ok:
                return verdict
        return self._judge(speech.text, request)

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
