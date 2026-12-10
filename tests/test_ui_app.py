from ui.app import can_skip, ends_wait, thinking_time
from ui.session import ChatLine


def tutor(id):
    return ChatLine(id, "oi", from_student=False)


def test_any_tutor_line_frees_the_input_when_not_waiting():
    assert ends_wait(tutor(0), None)


def test_only_a_tutor_line_after_the_send_ends_the_wait():
    # O aluno enviou quando a última mensagem vista tinha id 4.
    assert not ends_wait(tutor(3), 4)
    assert not ends_wait(tutor(4), 4)
    assert ends_wait(tutor(5), 4)


def test_student_lines_never_end_the_wait():
    assert not ends_wait(ChatLine(9, "oi", from_student=True), 4)
    assert not ends_wait(ChatLine(9, "oi", from_student=True), None)


def test_the_thinking_time_is_shown_in_whole_seconds_and_then_minutes():
    assert thinking_time(0.4) == "0 s"
    assert thinking_time(23.9) == "23 s"
    assert thinking_time(60) == "1 min"
    assert thinking_time(125) == "2 min 5 s"


def test_skip_needs_the_input_free_and_a_current_objective():
    assert can_skip(True, "o1")
    assert not can_skip(False, "o1")  # o tutor está pensando
    assert not can_skip(True, None)  # sem Objetivo atual, pular não faz nada