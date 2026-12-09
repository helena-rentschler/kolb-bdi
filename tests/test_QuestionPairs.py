import json

import pytest

from llm.QuestionPairs import QuestionPair, detect_subject, format_pairs, load_pairs, pairs_for

PAIRS = [
    QuestionPair("fracoes", "EC", "Você sabe o que é fração?", "Como você dividiria a pizza?", "pede definição"),
    QuestionPair("fracoes", "OR", "Percebeu que diminui?", "O que mudou?", "entrega"),
    QuestionPair("evaporacao", "EC", "A água evapora, né?", "O que você espera ver?", "entrega"),
    QuestionPair("geral", "EC", "Consegue imaginar?", "O que você faria primeiro?", "sim ou não"),
    QuestionPair("geral", "OR", "Viu que mudou?", "O que mudou?", "entrega"),
]


@pytest.mark.parametrize("text, subject", [
    ("Dividir uma pizza e dizer que fração foi comida", "fracoes"),
    ("Formular o que o denominador significa", "fracoes"),
    ("Separar os números naturais dos inteiros", "conjuntos_numericos"),
    ("Classificar 1/2 e √2 como racionais ou irracionais", "conjuntos_numericos"),
    ("Descrever para onde foi a água da camiseta no varal", "evaporacao"),
    ("Explicar o que é evaporação", "evaporacao"),
    ("Explicar a fotossíntese", "geral"),
])
def test_the_subject_is_found_by_fixed_keywords(text, subject):
    assert detect_subject(text) == subject


def test_the_pairs_of_the_subject_and_phase_come_before_the_general_ones():
    chosen = pairs_for(PAIRS, phase="EC", text="dividir a pizza em frações", k=3)

    assert [p.subject for p in chosen] == ["fracoes", "geral"]
    assert all(p.phase == "EC" for p in chosen)


def test_an_unknown_subject_gets_only_general_pairs():
    chosen = pairs_for(PAIRS, phase="OR", text="a fotossíntese da planta", k=3)

    assert [p.bad for p in chosen] == ["Viu que mudou?"]


def test_k_limits_the_pairs():
    assert len(pairs_for(PAIRS, phase="EC", text="frações", k=1)) == 1


def test_the_pairs_are_written_as_bad_good_and_why():
    text = format_pairs([PAIRS[0]])

    assert 'Ruim: "Você sabe o que é fração?" (pede definição)' in text
    assert 'Boa: "Como você dividiria a pizza?"' in text


def test_without_pairs_the_text_says_none():
    assert format_pairs([]) == "- nenhum"


def test_the_bank_in_the_repo_covers_every_phase_of_every_subject():
    pairs = load_pairs()

    for subject in ("fracoes", "conjuntos_numericos", "evaporacao", "geral"):
        for phase in ("EC", "OR", "CA", "EA"):
            (first,) = pairs_for(pairs, phase=phase, text=subject, k=1)
            assert first.subject == subject, (subject, phase)
    assert all(p.good.rstrip().endswith("?") and p.good.count("?") == 1 for p in pairs)


def test_an_unknown_phase_in_the_file_is_an_error(tmp_path):
    path = tmp_path / "pares.json"
    path.write_text(json.dumps([{"assunto": "geral", "fase": "XX", "ruim": "a", "boa": "b?", "porque": "c"}]),
                    encoding="utf-8")

    with pytest.raises(ValueError):
        load_pairs(path)


def test_the_ca_prompt_teaches_and_the_ec_prompt_avoids_the_subject_terms():
    """CA traz o conteúdo (experiência→teoria, construção junto, contraste, organização);
    EC ativa a intuição sem os termos que o aluno ainda vai aprender."""
    from pathlib import Path

    ca = Path("prompts/facilitator_ca_v7.md").read_text(encoding="utf-8")
    for idea in ("Ligue a experiência à teoria", "Construa junto", "Contraste com a ideia errada", "Organize o conhecimento"):
        assert idea in ca
    assert "Não entregue a resposta" not in ca
    ec = Path("prompts/facilitator_ec_v7.md").read_text(encoding="utf-8")
    assert "ativa a intuição" in ec and "não use na situação nem na pergunta os nomes do assunto" in ec
    judge = Path("prompts/facilitator_judge_v4.md").read_text(encoding="utf-8")
    assert "Na fase CA o tutor ensina" in judge and "$fase" in judge
