import pytest

from tools.check_test_case import CheckStatus, PropertySpec, TestCaseChecker, load_checker


@pytest.fixture
def fracoes() -> TestCaseChecker:
    return load_checker("fracoes")


@pytest.mark.parametrize(
    ("property", "input"),
    [
        ("equivalent", {"a": "2/4", "b": "1/2"}),
        ("greater_than", {"a": "2/3", "b": "3/5"}),
        ("less_than", {"a": "3/5", "b": "2/3"}),
        ("sum_equals", {"a": "1/2", "b": "1/3", "result": "5/6"}),
        ("difference_equals", {"a": "3/4", "b": "1/4", "result": "2/4"}),
        ("simplified_form", {"fraction": "2/4", "simplified": "1/2"}),
    ],
)
def test_true_property(fracoes, property, input):
    assert fracoes.check_test_case(input, property).status is CheckStatus.TRUE


@pytest.mark.parametrize(
    ("property", "input"),
    [
        ("equivalent", {"a": "2/4", "b": "2/3"}),
        ("greater_than", {"a": "3/5", "b": "2/3"}),
        ("less_than", {"a": "2/3", "b": "3/5"}),
        ("sum_equals", {"a": "1/2", "b": "1/3", "result": "2/5"}),
        ("difference_equals", {"a": "3/4", "b": "1/4", "result": "1/4"}),
        ("simplified_form", {"fraction": "2/4", "simplified": "2/4"}),
        ("simplified_form", {"fraction": "2/4", "simplified": "1/3"}),
    ],
)
def test_false_property(fracoes, property, input):
    assert fracoes.check_test_case(input, property).status is CheckStatus.FALSE


def test_unknown_property_is_unverifiable(fracoes):
    result = fracoes.check_test_case({"a": "1/2"}, "e_bonita")
    assert result.status is CheckStatus.UNVERIFIABLE
    assert not result.verified


@pytest.mark.parametrize(
    "input", [{"a": "1/2"}, {"a": "1/0", "b": "1/2"}, {"a": "meio", "b": "1/2"}, {"a": 0.5, "b": "1/2"}]
)
def test_malformed_input_is_unverifiable(fracoes, input):
    assert fracoes.check_test_case(input, "equivalent").status is CheckStatus.UNVERIFIABLE


def test_tool_spec_lists_the_subject_properties(fracoes):
    spec = fracoes.tool_spec()["function"]
    assert spec["name"] == "check_test_case"
    assert "equivalent" in spec["parameters"]["properties"]["property"]["enum"]


def test_call_tool_answers_with_serializable_status(fracoes):
    answer = fracoes.call_tool({"property": "equivalent", "input": {"a": "2/4", "b": "1/2"}})
    assert answer == {"status": "verdadeira", "reason": ""}
    assert fracoes.call_tool({"property": "x", "input": {}})["status"] == "nao_verificavel"


def test_property_without_implementation_is_rejected():
    with pytest.raises(ValueError):
        TestCaseChecker("x", [PropertySpec("p", "d", ())], {})


def test_subject_without_checks_is_rejected():
    with pytest.raises(ValueError):
        load_checker("geometria")
