from .Message import MessageType, Message
from collections.abc import Iterable
from .KnowledgeGraph import Concept, Relation

class Evidence:
    def __init__(
        self,
        description: str,
        type: MessageType,
        message: Message,
        *,
        fulfills_objective: bool | None = None,
        target_concepts: Iterable[Concept] = (),
        target_relations: Iterable[Relation] = (),
    ) -> None:
        if not isinstance(message, Message):
            raise TypeError("Uma evidência precisa de uma Message.")

        self.description = description
        # Preenchido pelo Orchestrator (L4): None enquanto não foi julgado.
        self.fulfills_objective = fulfills_objective
        self.type = MessageType(type)
        self._message = message
        self.target_concepts = tuple(target_concepts)
        self.target_relations = tuple(target_relations)

    @property
    def message(self) -> Message:
        return self._message

    def set_message(self, message: Message) -> None:
        if not isinstance(message, Message):
            raise TypeError("Uma evidência precisa de uma Message.")
        self._message = message