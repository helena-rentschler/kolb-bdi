"""Feature flag TUTOR_LLM_SUBJECT: o LLM monta o grafo (L1) e a árvore (L2)."""
import json
import time

import maspy.agent
import pytest
from maspy import Admin, Belief

from agents.Communicator import Communicator
from agents.Facilitator import FacilitatorEC
from cognitive_environment.ObjectiveTree import KOLB_PHASES
from llm.ExampleBank import KINDS, load_neutral_examples
from llm.forms import ExampleClaim, FacilitatorOutput
from llm.safeguards import check_example
from agents.Orchestrator import SUBJECT_FAILED, Orchestrator
from agents.Tracker import Tracker
from cognitive_environment.CognitiveEnvironment import ENV_NAME, CognitiveEnvironment
from llm.FakeLLM import FakeLLM
from llm.compose import ComposeRequest
from llm.LLMClient import CallPoint
from tests.conftest import percept_value

GRAPH = {
    "concepts": [
        {"id": "c1", "label": "ciclo da água", "importance": 0.9},
        {"id": "c2", "label": "evaporação: a água vira vapor com o calor", "importance": 0.8},
        {"id": "c3", "label": "condensação: o vapor vira gotas ao esfriar", "importance": 0.8},
        {"id": "c4", "label": "precipitação", "importance": 0.7},
    ],
    "relations": [
        {"id": "r1", "type": "faz_parte_de", "concept_a_id": "c2", "concept_b_id": "c1", "importance": 0.8},
        {"id": "r2", "type": "vem_depois_de", "concept_a_id": "c3", "concept_b_id": "c2", "importance": 0.7},
        {"id": "r3", "type": "vem_depois_de", "concept_a_id": "c4", "concept_b_id": "c3", "importance": 0.6},
    ],
}


def children(prefix, concepts):
    return [
        {"description": f"{prefix} {phase}", "kolb_phase": phase,
         "target_concepts": concepts, "target_relations": []}
        for phase in ("EC", "OR", "CA", "EA")
    ]


TREE = {
    "main_objective": "Explicar o caminho da água no ciclo",
    "objectives": [
        {"description": "A evaporação", "kolb_phase": "EC", "target_concepts": ["c2"],
         "target_relations": ["r1"], "children": children("evaporação", ["c2"])},
        {"description": "A condensação", "kolb_phase": "OR", "target_concepts": ["c3", "c4"],
         "target_relations": ["r2"], "children": children("condensação", ["c3"])},
    ],
}


@pytest.fixture
def start(tmp_path, monkeypatch):
    monkeypatch.setattr(maspy.agent, "IDLE_WAIT", 0.02)
    agents = []

    def run(responses, generate_subject=True):
        Admin().reset_instance()
        llm = FakeLLM(responses, log_path=tmp_path / "calls.jsonl")
        env = CognitiveEnvironment(ENV_NAME, user_id="aluno")
        communicator = Communicator()
        agents[:] = [
            communicator,
            Tracker(llm=llm, generate_subject=generate_subject),
            Orchestrator(llm=llm),
        ]
        Admin().connect_to(agents, env)
        Admin().start_agents(agents)
        Admin().start_event.set()
        communicator.add(Belief("Message_received", "quero entender o ciclo da água"))
        return env

    run.agents = agents
    yield run
    Admin().stop_agents(agents)


def wait_for(condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.02)
    return False


def current_goal(env):
    try:
        return percept_value(env, "current_goal")
    except Exception:
        return None


def test_with_the_flag_the_llm_builds_graph_and_tree(start):
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: TREE})

    assert wait_for(lambda: current_goal(env) is not None)
    tree = percept_value(env, "objective_tree")
    assert tree.main_objective == "Explicar o caminho da água no ciclo"
    assert current_goal(env).description == "evaporação EC"
    labels = {c.label for c in percept_value(env, "knowledge_graph").concepts}
    assert "precipitação" in labels


def test_a_tree_with_an_objective_that_needs_a_classroom_is_asked_again(start, tmp_path):
    classroom = {
        **TREE,
        "objectives": [
            {**TREE["objectives"][0], "children": children("Contar os alunos da turma na", ["c2"])},
            TREE["objectives"][1],
        ],
    }
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: [classroom, TREE]})

    assert wait_for(lambda: current_goal(env) is not None)
    assert current_goal(env).description == "evaporação EC"
    (l2,) = [c for c in map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
             if c["call_point"] == "L2"]
    assert l2["attempts"] == 2


def test_when_l1_fails_the_student_is_told_instead_of_getting_another_subject(start):
    """Sessão real: o aluno pediu roupa no varal e recebeu a trilha de frações."""
    env = start({CallPoint.L1: [None, None, GRAPH], CallPoint.L2: [TREE]})

    contents = lambda: [m.content for m in percept_value(env, "messages")]
    assert wait_for(lambda: SUBJECT_FAILED in contents(), timeout=15)
    labels = {c.label for c in percept_value(env, "knowledge_graph").concepts}
    assert "frações equivalentes" not in labels
    assert current_goal(env) is None

    start.agents[0].add(Belief("Message_received", "o caminho da água da chuva"))

    assert wait_for(lambda: current_goal(env) is not None, timeout=15)
    assert current_goal(env).description == "evaporação EC"


def test_without_the_flag_the_llm_is_not_asked(start, tmp_path):
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: TREE}, generate_subject=False)

    assert wait_for(lambda: current_goal(env) is not None)
    assert not (tmp_path / "calls.jsonl").exists()


def test_neutral_examples_cover_every_kind_and_phase():
    examples = load_neutral_examples()

    assert {(e.phase, e.kind) for e in examples} == {
        (phase, kind) for phase in KOLB_PHASES for kind in KINDS
    }
    assert not any("fraç" in e.text.casefold() for e in examples)


def test_without_checker_a_speech_cannot_propose_an_example():
    plain = FacilitatorOutput(text="O que você acha?", kind="free", phase="EC", test_case=None)
    with_example = plain.model_copy(
        update={"test_case": [ExampleClaim(property="sum_equals", input={"a": "1"})]}
    )

    assert check_example(plain, None).ok
    assert not check_example(with_example, None).ok


def test_with_the_flag_the_facilitator_uses_no_checker_and_neutral_speeches(tmp_path):
    Admin().reset_instance()
    facilitator = FacilitatorEC(
        FakeLLM({}, log_path=tmp_path / "calls.jsonl"), generate_subject=True
    )

    assert facilitator.guard.checker is None
    assert facilitator._properties() == ""
    assert {e.text for e in facilitator.examples} == {e.text for e in load_neutral_examples()}


def neutral_fallback(tmp_path, kind, focus=None):
    Admin().reset_instance()
    facilitator = FacilitatorEC(FakeLLM({}, log_path=tmp_path / "calls.jsonl"), generate_subject=True)
    request = ComposeRequest(
        kind=kind, phase="EC", turn_id=1, objective_id="o1",
        objective="Contar as frutas da fruteira e explicar como fez a contagem.",
        concepts=(), relations=(), focus=focus, history=(),
    )
    return facilitator.fallback_text(request)


def test_the_neutral_fallback_names_the_current_objective(tmp_path):
    text = neutral_fallback(tmp_path, "new_objective")

    assert "contar as frutas da fruteira e explicar como fez a contagem." in text
    assert "$" not in text


def test_the_neutral_deepen_fallback_names_what_is_missing(tmp_path):
    text = neutral_fallback(tmp_path, "deepen", focus="Explicar como fez a contagem")

    assert "falta explicar como fez a contagem." in text


def test_the_phase_written_at_the_end_of_an_objective_is_dropped(start):
    tree = {**TREE, "objectives": [
        {**TREE["objectives"][0], "children": [
            child | {"description": f"{child['description']} ({child['kolb_phase']})"}
            for child in children("evaporação", ["c2"])
        ]},
        TREE["objectives"][1],
    ]}
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: tree})

    assert wait_for(lambda: current_goal(env) is not None)
    assert current_goal(env).description == "evaporação EC"


def test_a_tree_that_does_not_start_with_an_experience_is_asked_again(start, tmp_path):
    abstract = {**TREE, "objectives": [{**o, "kolb_phase": "CA"} for o in TREE["objectives"]]}
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: [abstract, TREE]})

    assert wait_for(lambda: current_goal(env) is not None)
    assert current_goal(env).description == "evaporação EC"
    (l2,) = [c for c in map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
             if c["call_point"] == "L2"]
    assert l2["attempts"] == 2


def test_phases_out_of_order_are_put_in_order_without_asking_again(start, tmp_path):
    shuffled = {**TREE, "objectives": [
        TREE["objectives"][1],
        {**TREE["objectives"][0], "children": list(reversed(children("evaporação", ["c2"])))},
    ]}
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: shuffled})

    assert wait_for(lambda: current_goal(env) is not None)
    assert current_goal(env).description == "evaporação EC"
    branch = percept_value(env, "objective_tree").children[0]
    assert [child.kolb_phase for child in branch.children] == ["EC", "OR", "CA", "EA"]
    (l2,) = [c for c in map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
             if c["call_point"] == "L2"]
    assert l2["attempts"] == 1


def test_when_the_tree_fails_the_student_is_told_and_the_next_message_is_the_new_subject(start):
    env = start({CallPoint.L1: [GRAPH, GRAPH], CallPoint.L2: [None, None, TREE]})

    contents = lambda: [m.content for m in percept_value(env, "messages")]
    assert wait_for(lambda: SUBJECT_FAILED in contents(), timeout=15)
    assert not percept_value(env, "knowledge_graph").concepts
    assert current_goal(env) is None

    communicator = start.agents[0]
    communicator.add(Belief("Message_received", "o caminho da água da chuva"))

    assert wait_for(lambda: current_goal(env) is not None, timeout=15)
    assert percept_value(env, "learning_intent") == "o caminho da água da chuva"
    assert current_goal(env).description == "evaporação EC"


def test_repeated_or_missing_child_phases_are_assigned_by_position(start, tmp_path):
    """Sessão real: os filhos vieram OR, CA, EA, EA; a trilha falhava e o aluno repetia o pedido."""
    wrong = [child | {"kolb_phase": phase}
             for child, phase in zip(children("evaporação", ["c2"]), ("OR", "CA", "EA", "EA"))]
    tree = {**TREE, "objectives": [{**TREE["objectives"][0], "children": wrong}, TREE["objectives"][1]]}
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: tree})

    assert wait_for(lambda: current_goal(env) is not None)
    branch = percept_value(env, "objective_tree").children[0]
    assert [child.kolb_phase for child in branch.children] == ["EC", "OR", "CA", "EA"]
    assert current_goal(env).description == "evaporação EC"
    (l2,) = [c for c in map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
             if c["call_point"] == "L2"]
    assert l2["attempts"] == 1


@pytest.mark.parametrize(
    "description",
    [
        "Repetir o processo com outra panela de água",
        # sessão 12: "a mesma regra" antes de qualquer regra
        "Usar a mesma regra para calcular o desconto de uma calça de R$ 80,00 com 15% de desconto",
    ],
)
def test_a_first_objective_that_depends_on_an_earlier_one_is_asked_again(start, tmp_path, description):
    """Sessão real: a trilha começava por "Repetir o processo para outro produto", antes de qualquer processo."""
    first = children("evaporação", ["c2"])
    first[0] = first[0] | {"description": description}
    tree = {**TREE, "objectives": [{**TREE["objectives"][0], "children": first}, TREE["objectives"][1]]}
    env = start({CallPoint.L1: GRAPH, CallPoint.L2: [tree, TREE]})

    assert wait_for(lambda: current_goal(env) is not None)
    assert current_goal(env).description == "evaporação EC"
    (l2,) = [c for c in map(json.loads, (tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines())
             if c["call_point"] == "L2"]
    assert l2["attempts"] == 2
