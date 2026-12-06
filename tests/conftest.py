import itertools

import pytest

from cognitive_environment.CognitiveEnvironment import CognitiveEnvironment

_names = itertools.count()


@pytest.fixture
def env() -> CognitiveEnvironment:
    return CognitiveEnvironment(f"test_env_{next(_names)}", user_id="aluno")


def percept_value(environment: CognitiveEnvironment, name: str):
    return environment._percept(name).values
