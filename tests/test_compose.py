from cognitive_environment.Message import Message
from llm.compose import HISTORY_SIZE, build_compose_request
from llm.prompts import load_prompt
from tests.conftest import first_ec_objective


def test_the_request_carries_kind_phase_objective_focus_and_history():
    objective = first_ec_objective()
    messages = [
        Message(1, "User", "quero aprender frações"),
        Message(2, "System", "O que é uma fração para você?"),
        Message(3, "User", "metade de alguma coisa"),
    ]

    request = build_compose_request("insist", objective, messages, focus="confunde numerador com denominador")

    assert (request.kind, request.phase, request.turn_id) == ("insist", "EC", 3)
    assert request.objective == objective.description
    assert request.concepts == tuple((c.id, c.label) for c in objective.target_concepts)
    assert [rid for rid, _ in request.relations] == [r.id for r in objective.target_relations]
    assert request.focus == "confunde numerador com denominador"
    assert request.history == (
        "Aluno: quero aprender frações",
        "Tutor: O que é uma fração para você?",
        "Aluno: metade de alguma coisa",
    )


def test_the_history_keeps_only_the_latest_messages_and_the_request_can_be_hashed():
    messages = [Message(n, "User", f"mensagem {n}") for n in range(1, HISTORY_SIZE + 3)]

    request = build_compose_request("new_objective", first_ec_objective(), messages)

    assert len(request.history) == HISTORY_SIZE
    assert request.history[-1] == f"Aluno: mensagem {HISTORY_SIZE + 2}"
    assert hash(request) == hash(request)


def test_every_phase_prompt_renders_with_the_request_variables():
    request = build_compose_request("new_objective", first_ec_objective(), [])
    for phase in ("ec", "or", "ca", "ea"):
        text = load_prompt(f"facilitator_{phase}", 1).render(request.prompt_variables())
        assert request.objective in text
        assert "$" not in text
