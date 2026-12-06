from dataclasses import dataclass


@dataclass(eq=False)
class MetacognitiveProfile:
    reflection_depth_avg: float = 0.0
    strategy_awareness: float = 0.0

    def start(self) -> None:
        self.reflection_depth_avg = 0.0
        self.strategy_awareness = 0.0
