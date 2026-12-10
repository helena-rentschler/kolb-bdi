import json

import pytest
from pydantic import ValidationError

from llm.FakeLLM import FakeLLM
from llm.forms import (
    FacilitatorChoiceOutput,
    LacunaPhasesOutput,
    checklist_score,
    facilitator_form,
    fulfilment_form,
    objective_tree_form,
    reinforcement_fulfilment_form,
    tracker_form,
)
from llm.LLMClient import CallPoint, LLMError

MESSAGE = "Somei 1/2 com 1/3 e deu 2/5, porque somei os de cima e os de baixo."


def item(marked=False, quote=""):
    return {"marked": marked, "quote": quote}


def checklist(prefix, **marked):
    return {f"{prefix}{n}": marked.get(f"{prefix}{n}", item()) for n in range(1, 7)}


def tracker_answer(**changes):
    answer = {
        "message_type": "Answer",
        "concept_ids": ["fracao"],
        "relation_ids": [],
        "misconceptions": [
            {
                "misconception_id": "new",
                "description": "Soma numeradores e denominadores",
                "concept_ids": ["adicao"],
                "relation_ids": [],
                "quote": "somei os de cima e os de baixo",
            }
        ],
        "load_signals": checklist("c"),
        "reflection_signals": checklist("r", r2=item(True, "porque somei os de cima")),
    }
    return answer | changes


def tracker():
    return tracker_form(
        MESSAGE,
        concept_ids=["fracao", "adicao"],
        relation_ids=["r1", "r2"],
        active_misconception_ids=["m1"],
    )


def required_everywhere(node, defs):
    if "$ref" in node:
        return required_everywhere(defs[node["$ref"].split("/")[-1]], defs)
    for key in ("anyOf", "allOf"):
        for option in node.get(key, []):
            required_everywhere(option, defs)
    if node.get("type") == "array" and "items" in node:
        required_everywhere(node["items"], defs)
    if "properties" in node:
        assert set(node["required"]) == set(node["properties"])
        assert node["additionalProperties"] is False
        for child in node["properties"].values():
            required_everywhere(child, defs)


@pytest.fixture
def prompts_dir(tmp_path):
    (tmp_path / "turn_v1.md").write_text("Mensagem: $mensagem", encoding="utf-8")
    return tmp_path


def ask(prompts_dir, call_point, form, responses):
    llm = FakeLLM(
        {call_point: responses}, log_path=prompts_dir / "calls.jsonl", prompts_dir=prompts_dir
    )
    answer = llm.ask(
        call_point,
        form,
        message_id=3,
        prompt_name="turn",
        version=1,
        variables={"mensagem": MESSAGE},
    )
    return answer, [json.loads(line) for line in llm.log_path.read_text("utf-8").splitlines()]


def test_the_tracker_schema_closes_the_ids_of_the_turn():
    schema = tracker().model_json_schema()
    hit = schema["$defs"]["MisconceptionHitThisTurn"]["properties"]

    assert hit["misconception_id"]["enum"] == ["m1", "new"]
    assert hit["concept_ids"]["items"]["enum"] == ["fracao", "adicao"]
    assert schema["properties"]["relation_ids"]["items"]["enum"] == ["r1", "r2"]


def test_every_form_requires_every_field():
    forms = [
        tracker(),
        fulfilment_form(MESSAGE),
        reinforcement_fulfilment_form(MESSAGE, open_objective_ids=["o1", "o2"]),
        LacunaPhasesOutput,
        FacilitatorChoiceOutput,
        facilitator_form("insist", "OR"),
    ]
    for form in forms:
        schema = form.model_json_schema()
        required_everywhere(schema, schema.get("$defs", {}))


def test_a_valid_tracker_form_is_accepted(prompts_dir):
    answer, (record,) = ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer())

    assert answer.misconceptions[0].misconception_id == "new"
    assert checklist_score(answer.reflection_signals) == pytest.approx(1 / 6)
    assert record["attempts"] == 1


def test_an_invented_id_is_rejected_and_asked_again(prompts_dir):
    invented = tracker_answer(concept_ids=["bubble_sort"])

    answer, (record,) = ask(prompts_dir, CallPoint.L3, tracker(), [invented, tracker_answer()])

    assert answer.concept_ids == ["fracao"]
    assert record["attempts"] == 2


@pytest.mark.parametrize(
    "hit_changes",
    [{"misconception_id": "m9"}, {"relation_ids": ["r7"]}, {"concept_ids": ["potencia"]}],
)
def test_ids_invented_inside_a_misconception_are_rejected(prompts_dir, hit_changes):
    hit = tracker_answer()["misconceptions"][0] | hit_changes

    with pytest.raises(LLMError):
        ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[hit]))


def test_a_reappearing_misconception_uses_the_id_of_an_active_one(prompts_dir):
    hit = tracker_answer()["misconceptions"][0] | {"misconception_id": "m1", "description": ""}

    answer, _ = ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[hit]))

    assert answer.misconceptions[0].misconception_id == "m1"


def test_a_misconception_quoted_from_outside_the_message_is_dropped(prompts_dir):
    """Sessão real: o L3 citou a mensagem anterior do aluno, a saída inteira foi recusada
    duas vezes e o tutor ficou sem responder. Sem trecho na mensagem, o equívoco não tem evidência."""
    hit = tracker_answer()["misconceptions"][0] | {"quote": "multipliquei os numeradores"}

    answer, (record,) = ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[hit]))

    assert answer.misconceptions == []
    assert answer.concept_ids == ["fracao"]
    assert record["attempts"] == 1


def test_a_checklist_item_quoted_from_outside_the_message_is_unmarked(prompts_dir):
    signals = checklist("c", c1=item(True, "não entendi nada"))

    answer, _ = ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(load_signals=signals))

    assert answer.load_signals.c1.marked is False
    assert checklist_score(answer.load_signals) == 0


def test_a_quote_is_compared_ignoring_case_and_spacing(prompts_dir):
    hit = tracker_answer()["misconceptions"][0] | {"quote": "SOMEI os  de cima"}

    answer, _ = ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[hit]))

    assert answer.misconceptions[0].quote == "SOMEI os  de cima"


def test_a_marked_item_without_a_quote_is_rejected(prompts_dir):
    signals = checklist("c", c3=item(True, ""))

    with pytest.raises(LLMError):
        ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(load_signals=signals))


def test_an_omitted_field_is_rejected(prompts_dir):
    incomplete = tracker_answer()
    del incomplete["reflection_signals"]["r4"]

    with pytest.raises(LLMError, match="r4"):
        ask(prompts_dir, CallPoint.L3, tracker(), incomplete)


def test_a_new_misconception_needs_a_description_and_a_target(prompts_dir):
    hit = tracker_answer()["misconceptions"][0]

    for broken in (hit | {"description": " "}, hit | {"concept_ids": []}):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[broken]))


def test_a_fulfilment_needs_a_quote_from_the_message(prompts_dir):
    form = fulfilment_form(MESSAGE)

    answer, _ = ask(prompts_dir, CallPoint.L4, form, {"fulfilled": True, "quote": "deu 2/5", "missing": ""})
    assert answer.fulfilled

    for broken in (
        {"fulfilled": True, "quote": "deu 3/6", "missing": ""},
        {"fulfilled": True, "quote": "", "missing": ""},
        {"fulfilled": True, "quote": "deu 2/5"},
        {"fulfilled": True, "quote": "deu 2/5", "missing": "explicar a conta"},
    ):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L4, form, broken)


def test_an_unfulfilled_judgement_may_have_no_quote(prompts_dir):
    answer, _ = ask(
        prompts_dir, CallPoint.L4, fulfilment_form(MESSAGE), {"fulfilled": False, "quote": "", "missing": ""}
    )

    assert not answer.fulfilled


def test_an_unfulfilled_judgement_may_say_what_is_missing(prompts_dir):
    answer, _ = ask(
        prompts_dir,
        CallPoint.L4,
        fulfilment_form(MESSAGE),
        {"fulfilled": False, "quote": "deu 2/5", "missing": "explicar como somou"},
    )

    assert answer.missing == "explicar como somou"


def reinforcement(**changes):
    return {"fulfilled_ids": ["o1"], "quotes": {"o1": "deu 2/5", "o2": ""}} | changes


def test_reinforcement_ids_are_the_open_subobjectives(prompts_dir):
    form = reinforcement_fulfilment_form(MESSAGE, open_objective_ids=["o1", "o2"])
    schema = form.model_json_schema()
    assert schema["properties"]["fulfilled_ids"]["items"]["enum"] == ["o1", "o2"]

    answer, _ = ask(prompts_dir, CallPoint.L5, form, reinforcement())
    assert answer.fulfilled_quotes() == {"o1": "deu 2/5"}

    for broken in (
        reinforcement(fulfilled_ids=["o3"]),
        reinforcement(fulfilled_ids=["o1", "o1"]),
        reinforcement(quotes={"o1": "deu 3/6", "o2": ""}),
        reinforcement(quotes={"o1": "", "o2": ""}),
        reinforcement(quotes={"o1": "deu 2/5"}),
    ):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L5, form, broken)


def test_reinforcement_with_nothing_open_fulfils_nothing(prompts_dir):
    form = reinforcement_fulfilment_form(MESSAGE, open_objective_ids=[])

    answer, _ = ask(prompts_dir, CallPoint.L5, form, {"fulfilled_ids": [], "quotes": {}})

    assert answer.fulfilled_ids == []
    with pytest.raises(LLMError):
        ask(prompts_dir, CallPoint.L5, form, {"fulfilled_ids": ["o1"], "quotes": {}})


def test_the_hint_form_has_its_own_fact_field_placed_before_the_question(prompts_dir):
    """Sessão 15: mesmo com a regra no prompt, o qwen3 só descrevia a cena; a pista virou campo."""
    form = facilitator_form("relieve_load", "EC")
    parts = {
        "reconhecimento": "Você acha que 1/3 é maior porque 3 é maior que 2.",
        "situacao": "Imagine duas pizzas do mesmo tamanho, uma em 3 pedaços e outra em 2.",
        "pista": "Quanto mais pedaços a pizza tem, menor fica cada um. E qual é maior?",
        "pergunta": "Qual pedaço é maior?",
    }
    answer, _ = ask(prompts_dir, CallPoint.L8, form, {"kind": "relieve_load", "phase": "EC", "test_case": None} | parts)
    assert answer.to_output().text == (
        "Imagine duas pizzas do mesmo tamanho, uma em 3 pedaços e outra em 2. "
        "Quanto mais pedaços a pizza tem, menor fica cada um. Qual pedaço é maior?"
    )
    assert "pista" not in facilitator_form("insist", "EC").model_fields


@pytest.mark.parametrize(
    "phases, valid",
    [
        (["EC"], True),
        (["EC", "CA", "EA"], True),
        (["EC", "OR", "CA", "EA"], True),
        ([], False),
        (["OR", "EC"], False),
        (["EC", "OR", "OR"], False),
        (["EC", "OR", "CA", "EA", "EC"], False),
        (["EC", "XX"], False),
    ],
)
def test_lacuna_phases_are_one_to_four_distinct_starting_at_ec(phases, valid):
    if valid:
        assert LacunaPhasesOutput.model_validate({"phases": phases}).phases == phases
    else:
        with pytest.raises(ValidationError):
            LacunaPhasesOutput.model_validate({"phases": phases})


def test_the_facilitator_choice_is_a_kolb_phase():
    assert FacilitatorChoiceOutput.model_validate({"phase": "CA"}).phase == "CA"
    with pytest.raises(ValidationError):
        FacilitatorChoiceOutput.model_validate({"phase": "bubble"})


def test_the_facilitator_speech_repeats_the_requested_kind_and_phase(prompts_dir):
    form = facilitator_form("insist", "OR")
    speech = {
        "reconhecimento": "", "situacao": "", "pergunta": "E se somarmos só os de cima?",
        "kind": "insist", "phase": "OR", "test_case": None,
    }

    answer, _ = ask(prompts_dir, CallPoint.L8, form, speech)
    assert answer.to_output().text.startswith("E se")

    for broken in (
        speech | {"kind": "reorient"},
        speech | {"phase": "EC"},
        speech | {"pergunta": ""},
        {key: value for key, value in speech.items() if key != "test_case"},
    ):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L8, form, broken)


def test_the_speech_parts_join_into_at_most_three_sentences_with_one_final_question(prompts_dir):
    form = facilitator_form("deepen", "EC")
    base = {"kind": "deepen", "phase": "EC", "test_case": None}

    answer, _ = ask(prompts_dir, CallPoint.L8, form, base | {
        "reconhecimento": "Você contou 5 livros.", "situacao": "Pense no último número que disse.",
        "pergunta": "O que ele diz sobre a estante?",
    })
    assert answer.to_output().text == (
        "Você contou 5 livros. Pense no último número que disse. O que ele diz sobre a estante?"
    )

    with pytest.raises(LLMError):
        ask(prompts_dir, CallPoint.L8, form, base | {
            "reconhecimento": "", "situacao": "", "pergunta": "Conte os livros.",
        })


def test_a_hint_that_is_too_long_loses_the_recognition_not_the_hint(prompts_dir):
    """Sessão 14: a pista ("quanto mais partes, menor cada pedaço") era a 2ª frase da situação e o
    corte para 3 frases a tirava, mantendo o reconhecimento."""
    form = facilitator_form("relieve_load", "EC")
    parts = {
        "reconhecimento": "Você perguntou qual é maior, 1/4 ou 1/2.",
        "situacao": "Imagine duas barras iguais, uma em 4 partes e outra em 2. "
                    "Quanto mais partes a barra tem, menor fica cada pedaço.",
        "pergunta": "Qual pedaço é maior?",
        "pista": "",
    }
    answer, _ = ask(prompts_dir, CallPoint.L8, form, {"kind": "relieve_load", "phase": "EC", "test_case": None} | parts)
    assert answer.to_output().text == (
        "Imagine duas barras iguais, uma em 4 partes e outra em 2. "
        "Quanto mais partes a barra tem, menor fica cada pedaço. Qual pedaço é maior?"
    )


@pytest.mark.parametrize(
    ("parts", "expected"),
    [
        # pergunta a mais na situação (o caso mais comum do qwen3): fica só a pergunta do fim
        (
            {"reconhecimento": "Você acha que 20% de 50 é 20.",
             "situacao": "Se o desconto fosse 10%, você pagaria 5 reais a menos. E se fosse 20%?",
             "pergunta": "Como você descobriu?"},
            "Você acha que 20% de 50 é 20. Se o desconto fosse 10%, você pagaria 5 reais a menos. "
            "Como você descobriu?",
        ),
        # pergunta no reconhecimento
        (
            {"reconhecimento": "Você já pensou nisso?", "situacao": "Imagine 3 livros.",
             "pergunta": "Quantos são?"},
            "Imagine 3 livros. Quantos são?",
        ),
        # duas perguntas na `pergunta`: fica a última
        (
            {"reconhecimento": "", "situacao": "", "pergunta": "Quantos são? E por quê?"},
            "E por quê?",
        ),
        # frases demais: a fala é cortada em 3, com a pergunta no fim
        (
            {"reconhecimento": "Você contou 5.", "situacao": "Uma. Duas. Três.",
             "pergunta": "Quantos são?"},
            "Você contou 5. Uma. Quantos são?",
        ),
        # sessão 4: a última pergunta era de sim ou não; fica a última pergunta aberta
        (
            {"reconhecimento": "Certo: 3 pedaços é mais que 2.", "situacao": "Imagine a mesma barra.",
             "pergunta": "Como você compara as frações? Você consegue explicar por quê?"},
            "Certo: 3 pedaços é mais que 2. Imagine a mesma barra. Como você compara as frações?",
        ),
        # sessão 5: "Você consegue imaginar como…?" pede o como; vira a pergunta aberta que ela já é
        (
            {"reconhecimento": "", "situacao": "Pense na camiseta no varal.",
             "pergunta": "Você consegue imaginar como a água sai do tecido e vai para o ar?"},
            "Pense na camiseta no varal. Como a água sai do tecido e vai para o ar?",
        ),
        (
            {"reconhecimento": "", "situacao": "Olhe a xícara.",
             "pergunta": "Você sabe dizer o que aconteceu com a água?"},
            "Olhe a xícara. O que aconteceu com a água?",
        ),
        # sessão 7: o reconhecimento veio sem ponto e colava na situação ("dentro dele Vamos imaginar")
        (
            {"reconhecimento": "Você acha que o sol puxa a água pra dentro dele",
             "situacao": "Vamos imaginar a camisa no quarto", "pergunta": "O que acontece com ela?"},
            "Você acha que o sol puxa a água pra dentro dele. Vamos imaginar a camisa no quarto. "
            "O que acontece com ela?",
        ),
        # sessão 13: o "você consegue ver" vinha depois de um começo ("Com o desenho, …")
        (
            {"reconhecimento": "", "situacao": "Desenhe duas pizzas iguais.",
             "pergunta": "Com o desenho, você consegue ver qual das duas partes é maior?"},
            "Desenhe duas pizzas iguais. Com o desenho, qual das duas partes é maior?",
        ),
        # sem pergunta na `pergunta`, mas com uma na situação: ela vira a pergunta final
        (
            {"reconhecimento": "", "situacao": "Imagine 3 livros. Quantos são?", "pergunta": "Pense bem."},
            "Imagine 3 livros. Pense bem. Quantos são?",
        ),
    ],
)
def test_a_misshapen_speech_is_repaired_instead_of_refused(prompts_dir, parts, expected):
    """Sessão real: o qwen3 punha pergunta na situação e a fala inteira ia para a reserva genérica."""
    form = facilitator_form("deepen", "EC")
    answer, _ = ask(prompts_dir, CallPoint.L8, form, {"kind": "deepen", "phase": "EC", "test_case": None} | parts)
    text = answer.to_output().text
    assert text == expected
    assert text.count("?") == 1 and text.endswith("?")


def _tree(top_count, description="Separar 3, -2 e 0,5 e explicar a escolha"):
    leaf = lambda phase: {"description": f"{description} {phase}", "kolb_phase": phase,
                          "target_concepts": ["c1"], "target_relations": []}
    top = {**leaf("EC"), "description": "Números que servem para contar",
           "children": [leaf(p) for p in ("EC", "OR", "CA", "EA")]}
    return {"main_objective": "Saber classificar números", "objectives": [top] * top_count}


@pytest.mark.parametrize("count, valid", [(1, False), (2, True), (3, True), (4, False)])
def test_the_tree_has_two_or_three_first_level_objectives(count, valid):
    """Sessão 2026-12-08_172209: 4 ramos, 20 objetivos para uma conversa de ~10 mensagens."""
    form = objective_tree_form(concept_ids=["c1"], relation_ids=[])
    if valid:
        form.model_validate(_tree(count))
    else:
        with pytest.raises(ValidationError):
            form.model_validate(_tree(count))


@pytest.mark.parametrize("description, valid", [
    ("Contar os alunos da sala e explicar como a contagem começa", False),  # 2026-12-08_172209
    ("Imaginar a fila da escola na sala e explicar quantos faltam", False),
    ("Contar os colegas da turma e explicar como contou", False),
    ("Contar as cadeiras da sala de estar e explicar como contou", True),
    ("Contar os livros da estante e explicar como contou", True),
])
def test_an_objective_that_needs_a_classroom_is_rejected(description, valid):
    form = objective_tree_form(concept_ids=["c1"], relation_ids=[])
    if valid:
        form.model_validate(_tree(2, description))
    else:
        with pytest.raises(ValidationError):
            form.model_validate(_tree(2, description))


@pytest.mark.parametrize("ec_child, valid", [
    ("Descrever o que os números que não servem para contar têm em comum", False),  # 2026-12-08_183723
    ("Dizer o que os números 2 e 6 da fração 2/6 contaram na barra de chocolate", False),  # _184021
    ("Explicar com as próprias palavras o que é evaporação", False),
    ("Separar os números 3, −2 e 0,5 entre os que servem para contar e explicar a escolha", True),
    ("Estender uma camiseta molhada no varal e descrever o que acontece com ela", True),
])
def test_the_ec_child_starts_with_something_to_do_not_only_to_describe(ec_child, valid):
    """O aluno começa pelo filho EC: se ele só pede descrever, a experiência nunca acontece."""
    tree = _tree(2)
    first = tree["objectives"][0]
    tree["objectives"] = [{**first, "children": [{**first["children"][0], "description": ec_child},
                                                 *first["children"][1:]]}, first]
    form = objective_tree_form(concept_ids=["c1"], relation_ids=[])
    if valid:
        form.model_validate(tree)
    else:
        with pytest.raises(ValidationError):
            form.model_validate(tree)


def test_a_later_child_may_only_ask_to_describe():
    tree = _tree(2)
    first = tree["objectives"][0]
    tree["objectives"][0] = {**first, "children": [first["children"][0],
                                                   {**first["children"][1], "description": "Descrever o que mudou"},
                                                   *first["children"][2:]]}
    objective_tree_form(concept_ids=["c1"], relation_ids=[]).model_validate(tree)


@pytest.mark.parametrize("title, valid", [
    ("Separar os números 5, −3, 0, 1/2 e 8 entre os que usamos para contar objetos e os outros", False),  # _184833
    ("Dividir uma barra de chocolate em 8 partes iguais", False),  # _185149
    ("Estender uma camiseta molhada no varal", False),  # _185424
    ("Números que servem para contar", True),
    ("Frações impróprias e números mistos", True),
    ("A água que some da roupa", True),
])
def test_a_first_level_objective_is_a_short_title_without_a_verb(title, valid):
    """O modelo punha a experiência no objetivo de cima, que o aluno não faz (v3 e v4)."""
    tree = _tree(2)
    tree["objectives"] = [{**tree["objectives"][0], "description": title}, tree["objectives"][1]]
    form = objective_tree_form(concept_ids=["c1"], relation_ids=[])
    if valid:
        form.model_validate(tree)
    else:
        with pytest.raises(ValidationError):
            form.model_validate(tree)


@pytest.mark.parametrize("child, valid", [
    ("Dividir uma pizza em 6 partes iguais, pegar 4 e dizer se é fração própria ou imprópria", False),  # _185149
    ("Colocar duas camisetas no varal e dizer qual seca primeiro", False),
    ("Dividir uma pizza em 6 partes iguais, pegar 4 e explicar como compara a parte com o todo", True),
])
def test_an_objective_that_asks_to_choose_between_options_is_rejected(child, valid):
    """"Dizer se" leva a pergunta de sim ou não, o juiz reprova e sai a fala reserva (_185149)."""
    tree = _tree(2)
    first = tree["objectives"][0]
    tree["objectives"] = [{**first, "children": [{**first["children"][0], "description": child},
                                                 *first["children"][1:]]}, first]
    form = objective_tree_form(concept_ids=["c1"], relation_ids=[])
    if valid:
        form.model_validate(tree)
    else:
        with pytest.raises(ValidationError):
            form.model_validate(tree)
