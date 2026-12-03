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
        self.create(Percept("objective_tree",ObjectiveTree()))
        self.create(Percept("knowledge_graph",KnowledgeGraph()))
        self.create(Percept("cognitive_profile",CognitiveProfile()))
        self.create(Percept("metacognitive_profile",MetacognitiveProfile()))
        self.create(Percept("messages",[]))
        self.create(Percept("misconceptions",[]))
        self.create(Percept("evidences",[]))

