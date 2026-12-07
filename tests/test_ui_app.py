from ui.app import ends_wait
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
