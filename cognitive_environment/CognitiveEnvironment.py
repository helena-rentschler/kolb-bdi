from collections.abc import Iterable
from maspy import Environment, Percept
from .CognitiveProfile import CognitiveProfile
from .Evidence import Evidence
from .KnowledgeGraph import Concept, KnowledgeGraph, Relation
from .Message import Message
from .MetacognitiveProfile import MetacognitiveProfile
from .Misconception import Misconception
from .ObjectiveTree import KolbPhase, Objective, ObjectiveTree


class CognitiveEnvironment(Environment):

    def __init__(
        self,
        env_name: str,
        *,
        user_id: str,
    ) -> None:
        super().__init__(env_name)
        self.user_id = user_id
        self.objective_tree = ObjectiveTree()
        self.knowledge_graph = KnowledgeGraph()
        self.cognitive_profile = CognitiveProfile()
        self.metacognitive_profile = MetacognitiveProfile()
        self.current_goal = self.objective_tree.children[0]
        self.messages: list[Message] = []
        self.evidences: list[Evidence] = []
        self.misconceptions: list[Misconception] = []

