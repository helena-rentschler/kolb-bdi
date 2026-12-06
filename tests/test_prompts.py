import pytest

from llm.prompts import load_prompt


def test_a_prompt_is_loaded_by_name_and_version(tmp_path):
    (tmp_path / "tracker_v1.md").write_text("Versão um: $mensagem", encoding="utf-8")
    (tmp_path / "tracker_v2.md").write_text("Versão dois: $mensagem", encoding="utf-8")

    prompt = load_prompt("tracker", 2, tmp_path)

    assert prompt.id == "tracker_v2"
    assert prompt.render({"mensagem": "troquei {a} por {b}"}) == "Versão dois: troquei {a} por {b}"


def test_a_missing_variable_is_an_error(tmp_path):
    (tmp_path / "tracker_v1.md").write_text("$mensagem", encoding="utf-8")

    with pytest.raises(KeyError):
        load_prompt("tracker", 1, tmp_path).render({})


def test_a_missing_version_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_prompt("tracker", 3, tmp_path)
