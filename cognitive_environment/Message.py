from enum import Enum
from dataclasses import dataclass

class MessageType(str, Enum):
    QUESTION = "Question"
    ANSWER = "Answer"
    REQUEST_EXAMPLE = "Request_example"
    REQUEST_HELP = "Request_help"

@dataclass(eq=False)
class Message:
    role: str
    content: str