from dataclasses import dataclass


@dataclass(eq=False)
class CognitiveProfile:
    cognitive_load: float = 0.0
    engagement: float = 0.0
    curiosity_triggered: bool = False

    def start(self) -> None:
        self.cognitive_load = 0.0
        self.engagement = 0.0
        self.curiosity_triggered = False