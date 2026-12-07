import pytest
from pydantic import BaseModel

from llm.FakeLLM import FakeLLM
from llm.LLMClient import CallPoint, LLMError


class Fulfilment(BaseModel):
    fulfilled: bool
    quote: str


@pytest.fixture
def prompts_dir(tmp_path):
    (tmp_path / "fulfilment_v1.md").write_text("Mensagem: $mensagem", encoding="utf-8")
    return tmp_path


def fake(prompts_dir, responses) -> FakeLLM:
    return FakeLLM(responses, log_path=prompts_dir / "calls.jsonl", prompts_dir=prompts_dir)


def ask(llm, call_point=CallPoint.L4):
    return llm.ask(
        call_point,
        Fulfilment,
        message_id=7,
        prompt_name="fulfilment",
        version=1,
        variables={"mensagem": "somei os de baixo"},
    )


def test_a_plan_receives_a_validated_object_for_its_call_point(prompts_dir):
    llm = fake(
        prompts_dir,
        {
            CallPoint.L4: {"fulfilled": True, "quote": "somei"},
            CallPoint.L5: Fulfilment(fulfilled=False, quote="os de baixo"),
        },
    )

    assert ask(llm) == Fulfilment(fulfilled=True, quote="somei")
    assert ask(llm, CallPoint.L5) == Fulfilment(fulfilled=False, quote="os de baixo")
    assert ask(llm) == Fulfilment(fulfilled=True, quote="somei")


def test_the_eight_call_points_of_the_architecture_exist_plus_the_judge_and_the_simulated_student():
    assert [point.value for point in CallPoint] == [*(f"L{n}" for n in range(1, 9)), "L8J", "SIM"]


def test_a_list_of_responses_is_consumed_in_order(prompts_dir):
    llm = fake(
        prompts_dir,
        {CallPoint.L4: [{"fulfilled": False, "quote": "a"}, {"fulfilled": True, "quote": "b"}]},
    )

    assert [ask(llm).quote, ask(llm).quote] == ["a", "b"]
    with pytest.raises(LLMError):
        ask(llm)


def test_a_call_point_without_a_response_is_an_error(prompts_dir):
    with pytest.raises(LLMError, match="L4"):
        ask(fake(prompts_dir, {}))


def test_an_invalid_response_is_asked_again(prompts_dir):
    llm = fake(prompts_dir, {CallPoint.L4: ["não é JSON", {"fulfilled": True, "quote": "x"}]})

    assert ask(llm).fulfilled


def test_it_gives_up_after_the_maximum_number_of_attempts(prompts_dir):
    llm = fake(prompts_dir, {CallPoint.L4: {"fulfilled": "talvez"}})

    with pytest.raises(LLMError):
        ask(llm)
