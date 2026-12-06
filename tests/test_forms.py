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


def test_a_quote_that_is_not_in_the_message_is_rejected(prompts_dir):
    hit = tracker_answer()["misconceptions"][0] | {"quote": "multipliquei os numeradores"}

    with pytest.raises(LLMError, match="Trecho"):
        ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(misconceptions=[hit]))


def test_a_quote_in_a_checklist_item_must_also_be_in_the_message(prompts_dir):
    signals = checklist("c", c1=item(True, "não entendi nada"))

    with pytest.raises(LLMError):
        ask(prompts_dir, CallPoint.L3, tracker(), tracker_answer(load_signals=signals))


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

    answer, _ = ask(prompts_dir, CallPoint.L4, form, {"fulfilled": True, "quote": "deu 2/5"})
    assert answer.fulfilled

    for broken in (
        {"fulfilled": True, "quote": "deu 3/6"},
        {"fulfilled": True, "quote": ""},
        {"fulfilled": True},
    ):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L4, form, broken)


def test_an_unfulfilled_judgement_may_have_no_quote(prompts_dir):
    answer, _ = ask(
        prompts_dir, CallPoint.L4, fulfilment_form(MESSAGE), {"fulfilled": False, "quote": ""}
    )

    assert not answer.fulfilled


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
    speech = {"text": "E se somarmos só os de cima?", "kind": "insist", "phase": "OR", "test_case": None}

    answer, _ = ask(prompts_dir, CallPoint.L8, form, speech)
    assert answer.text.startswith("E se")

    for broken in (
        speech | {"kind": "reorient"},
        speech | {"phase": "EC"},
        speech | {"text": ""},
        {key: value for key, value in speech.items() if key != "test_case"},
    ):
        with pytest.raises(LLMError):
            ask(prompts_dir, CallPoint.L8, form, broken)
