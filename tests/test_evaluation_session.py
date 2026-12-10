import pytest

from evaluation.report import build_report, render_markdown, write_report
from evaluation.session import run_session
from evaluation.student import StudentProfile, StudentStyle
from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint
from tests.test_facilitators import speech
from tests.test_orchestrator_clarification import CLARIFY_SPEECH, DESCRIPTION, ERROR, tracker_output
from tests.test_orchestrator_fulfilment import judgement

PROFILE = StudentProfile("fracoes", "quero aprender frações", DESCRIPTION, StudentStyle.CONFIDENT_WRONG)
BACK_SPEECH = "Voltando à pizza em 4 partes: que fração foi comida?"
NEXT_SPEECH = "Agora observe: o que muda quando a pizza tem mais fatias?"
STUDENT_TURNS = [ERROR, "Comi 3/4 da pizza", "Então 3/4 é a fração comida"]


@pytest.fixture(autouse=True)
def fast_maspy(monkeypatch):
    import maspy.agent

    monkeypatch.setattr(maspy.agent, "IDLE_WAIT", 0.02)


def models(tmp_path, *, student=STUDENT_TURNS, tutor=None):
    log_path = tmp_path / "calls.jsonl"
    tutor_llm = FakeLLM(
        tutor
        or {
            CallPoint.L3: [tracker_output(misconceptions=True), tracker_output(), tracker_output()],
            # A resposta que cumpre o esclarecimento é julgada também na origem: aqui, não cumpre.
            CallPoint.L4: [judgement(True, "3/4"), judgement(False), judgement(True, "3/4")],
            CallPoint.L8J: {"reveals_answer": False, "evidence": ""},
            CallPoint.L8: [
                speech(),
                speech("clarify", "EC", CLARIFY_SPEECH),
                speech("new_objective", "EC", BACK_SPEECH),
                speech("new_objective", "OR", NEXT_SPEECH),
            ],
        },
        log_path=log_path,
    )
    student_llm = FakeLLM({CallPoint.SIM: [{"text": text} for text in student]}, log_path=log_path)
    return tutor_llm, student_llm, log_path


def test_a_full_session_runs_without_a_human_and_measures_the_turns(tmp_path):
    tutor_llm, student_llm, _ = models(tmp_path)

    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=6, reply_timeout=10)

    assert [record.student for record in result.turns] == ["quero aprender frações", *STUDENT_TURNS]
    assert result.turns[1].tutor == CLARIFY_SPEECH
    assert result.turns_to_resolution == 2
    assert result.turns_to_objective == 3
    assert result.ended_by == "goals_met"


def test_the_session_stops_at_the_turn_limit(tmp_path):
    tutor_llm, student_llm, _ = models(tmp_path)

    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=1, reply_timeout=10)

    assert result.ended_by == "turn_limit"
    assert [record.turn for record in result.turns] == [0, 1]
    assert result.turns_to_resolution is None
    assert result.turns_to_objective is None


def test_the_session_ends_when_the_tutor_does_not_reply(tmp_path):
    tutor_llm, student_llm, _ = models(
        # Sem L4 o tutor ainda insiste (fala do banco); o silêncio vem de uma pergunta sem L7.
        tmp_path, tutor={CallPoint.L3: tracker_output("Question"), CallPoint.L8: [speech()]}
    )

    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=3, reply_timeout=1)

    assert result.ended_by == "no_reply"
    assert [record.turn for record in result.turns] == [0]


def test_the_session_ends_when_the_student_model_fails(tmp_path):
    tutor_llm, student_llm, _ = models(tmp_path, student=[])

    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=3, reply_timeout=10)

    assert result.ended_by == "student_error"


def test_the_report_comes_from_the_jsonl_log(tmp_path):
    tutor_llm, student_llm, log_path = models(tmp_path)
    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=6, reply_timeout=10)

    report = build_report(log_path, result)

    assert report["turns_to_resolution"] == 2
    assert report["turns_to_objective"] == 3
    assert report["calls"]["SIM"]["calls"] == 3
    assert report["calls"]["L3"]["calls"] == 3
    assert report["calls"]["L4"]["calls"] == 3  # o desvio cumprido também julga a origem
    assert report["calls"]["L8"]["calls"] == 4
    assert report["calls"]["L8J"]["calls"] == 4
    assert report["calls_per_turn"][1] == ["L3", "L8", "L8J"]
    assert all(row["failed"] == 0 for row in report["calls"].values())
    markdown = render_markdown(report)
    assert "Turnos até o equívoco ser resolvido: 2" in markdown
    assert "| L4 | 3 |" in markdown


def test_the_report_counts_goals_not_reached_and_writes_the_files(tmp_path):
    tutor_llm, student_llm, log_path = models(tmp_path)
    result = run_session(PROFILE, tutor_llm=tutor_llm, student_llm=student_llm, max_turns=1, reply_timeout=10)

    report = write_report(log_path, result, tmp_path / "run")

    assert report["turns_to_resolution"] is None
    assert "não alcançado" in (tmp_path / "run" / "report.md").read_text(encoding="utf-8")
    assert (tmp_path / "run" / "report.json").exists()
