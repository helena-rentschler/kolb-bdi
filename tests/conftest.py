import itertools
import time
from functools import cache

import pytest

from cognitive_environment.CognitiveEnvironment import CognitiveEnvironment
from cognitive_environment.mock_data import load_mock

_names = itertools.count()


@pytest.fixture
def env() -> CognitiveEnvironment:
    return CognitiveEnvironment(f"test_env_{next(_names)}", user_id="aluno")


@pytest.fixture
def fracoes(env):
    """A sessão de frações logo depois da intenção de aprendizagem."""
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))
    env.selectFirstObjective("Orchestrator")
    return env


def percept_value(environment: CognitiveEnvironment, name: str):
    return environment._percept(name).values


@cache
def first_ec_objective():
    """O primeiro objetivo EC da árvore de frações, montado fora dos agentes."""
    env = CognitiveEnvironment(f"unit_{time.monotonic_ns()}", user_id="aluno")
    env.loadKnowledgeGraph("Tracker", load_mock("fracoes", "knowledge_graph"))
    env.loadObjectiveTree("Orchestrator", load_mock("fracoes", "objective_tree"))
    return env.selectFirstObjective("Orchestrator")


def speech_parts(text, kind, phase, test_case=None):
    """A resposta do L8 em partes: a última frase vira a pergunta e o resto, a situação."""
    from llm.forms import split_sentences

    *before, question = split_sentences(text)
    if kind == "relieve_load":
        # A pista tem campo próprio: a frase antes da pergunta é o fato.
        *before, hint = before or [""]
        return speech_parts(" ".join([*before, question]), "free", phase, test_case) | {"kind": kind, "pista": hint}
    return {
        "reconhecimento": "",
        "situacao": " ".join(before),
        "pergunta": question,
        "kind": kind,
        "phase": phase,
        "test_case": test_case,
    }
