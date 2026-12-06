from .Message import Message
from collections.abc import Iterable
from .KnowledgeGraph import Concept, Relation

class Misconception:
    def __init__(
        self,
        description: str,
        importance: float,
        messages: Iterable[Message],
        confidence: int,
        *,
        active: bool = True,
        age: int = 0,
        target_concepts: Iterable[Concept] = (),
        target_relations: Iterable[Relation] = (),
    ) -> None:
        self._messages = list(messages)
        if not self._messages:
            raise ValueError("Uma misconception precisa de pelo menos uma mensagem.")
        if any(not isinstance(message, Message) for message in self._messages):
            raise TypeError("Todas as mensagens devem ser instâncias de Message.")

        self.description = description
        self.importance = importance
        self.active = active
        self.age = age
        self.confidence = confidence
        self.target_concepts = tuple(target_concepts)
        self.target_relations = tuple(target_relations)

    @property
    def messages(self) -> tuple[Message, ...]:
        return tuple(self._messages)

    def add_message(self, message: Message) -> None:
        if not isinstance(message, Message):
            raise TypeError("A mensagem deve ser uma instância de Message.")
        self._messages.append(message)

    def replace_messages(self, messages: Iterable[Message]) -> None:
        replacements = list(messages)
        if not replacements:
            raise ValueError("Uma misconception precisa de pelo menos uma mensagem.")
        if any(not isinstance(message, Message) for message in replacements):
            raise TypeError("Todas as mensagens devem ser instâncias de Message.")
        self._messages = replacements