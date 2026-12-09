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


def test_a_hint_request_names_the_most_important_concept_of_the_objective():
    """Sessão 8: com a instrução genérica, o qwen3 escrevia outra pergunta e nenhuma pista."""
    objective = first_ec_objective()
    main = max(objective.target_concepts, key=lambda concept: concept.importance)

    hint = build_compose_request("relieve_load", objective, [])
    other = build_compose_request("insist", objective, [])

    assert hint.hint == main.label
    assert hint.prompt_variables()["pista"] == main.label
    assert other.prompt_variables()["pista"] == "nenhuma"


def test_the_hint_skips_what_the_conversation_already_named():
    """Sessão 9: a pista foi "água na roupa: líquido que gruda nas fibras", o que o aluno já sabia."""
    objective = first_ec_objective()
    candidates = sorted(
        {c for r in objective.target_relations for c in (r.concept_a, r.concept_b)} | set(objective.target_concepts),
        key=lambda concept: concept.importance,
        reverse=True,
    )
    named, expected = candidates[0], candidates[1]
    messages = [Message(1, "User", f"acho que é {named.label.split(':')[0]}")]

    assert build_compose_request("relieve_load", objective, messages).hint == expected.label


def test_the_hint_prompts_ask_to_state_the_hint():
    request = build_compose_request("relieve_load", first_ec_objective(), [])
    for phase in ("ec", "or", "ca", "ea"):
        text = load_prompt(f"facilitator_{phase}", 5).render(request.prompt_variables())
        assert f"Pista a dar: {request.hint}" in text
        assert "$" not in text


def test_a_second_hint_does_not_repeat_the_one_the_tutor_already_gave():
    """Sessão 11: dois pedidos de dica seguidos receberam a mesma pista, "porcentagem: parte de 100"."""
    objective = first_ec_objective()
    first = build_compose_request("relieve_load", objective, []).hint
    definition = first.split(":", 1)[-1].strip()
    messages = [Message(1, "User", "me dá uma dica?"), Message(2, "System", f"Uma pista: {definition}. E agora?")]

    second = build_compose_request("relieve_load", objective, messages).hint

    assert second is not None and second != first
