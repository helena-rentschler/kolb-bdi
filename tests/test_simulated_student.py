import json

import pytest

from evaluation.student import STYLE_DESCRIPTIONS, SimulatedStudent, StudentProfile, StudentStyle, Turn
from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint, LLMError

MISCONCEPTION = "acha que 3/4 é maior que 1/2 porque 4 é maior que 2"


def profile(style=StudentStyle.CONFIDENT_WRONG):
    return StudentProfile("fracoes", "quero aprender frações", MISCONCEPTION, style)


def student(tmp_path, responses, style=StudentStyle.CONFIDENT_WRONG):
    llm = FakeLLM({CallPoint.SIM: responses}, log_path=tmp_path / "calls.jsonl")
    return SimulatedStudent(llm, profile(style)), llm


def test_the_first_message_is_the_learning_intent_without_calling_the_llm(tmp_path):
    simulated, llm = student(tmp_path, [])

    assert simulated.reply([], message_id=0) == "quero aprender frações"
    assert not llm.log_path.exists()


def test_the_reply_comes_from_the_llm_with_the_planted_misconception_and_the_history(tmp_path):
    simulated, llm = student(tmp_path, [{"text": "3/4 é maior que 1/2 porque 4 é maior que 2."}])
    history = [Turn("Aluno", "quero aprender frações"), Turn("Tutor", "Imagine uma pizza em 4 partes.")]

    text = simulated.reply(history, message_id=1)

    assert text == "3/4 é maior que 1/2 porque 4 é maior que 2."
    (call,) = map(json.loads, llm.log_path.read_text(encoding="utf-8").splitlines())
    assert call["call_point"] == "SIM"
    assert call["prompt_version"] == "simulated_student_v1"
    assert MISCONCEPTION in call["input"]
    assert "Tutor: Imagine uma pizza em 4 partes." in call["input"]


@pytest.mark.parametrize("style", list(StudentStyle))
def test_each_style_changes_the_prompt(tmp_path, style):
    simulated, llm = student(tmp_path, [{"text": "ok"}], style)

    simulated.reply([Turn("Tutor", "Olá")], message_id=1)

    assert STYLE_DESCRIPTIONS[style] in llm.log_path.read_text(encoding="utf-8")


def test_an_invalid_output_raises_llm_error(tmp_path):
    simulated, _ = student(tmp_path, [{"text": ""}, {"text": ""}])

    with pytest.raises(LLMError):
        simulated.reply([Turn("Tutor", "Olá")], message_id=1)
