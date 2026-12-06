from .Message import MessageType, Message
from collections.abc import Iterable
from .KnowledgeGraph import Concept, Relation

class Evidence:
    def __init__(
        self,
        description: str,
        result: str,
        type: MessageType,
        message: Message,
        confidence: int,
        *,
        target_concepts: Iterable[Concept] = (),
        target_relations: Iterable[Relation] = (),
    ) -> None:
        if not isinstance(message, Message):
            raise TypeError("Uma evidência precisa de uma Message.")

        self.description = description
        self.result = result
        self.type = MessageType(type)
        self.confidence = confidence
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