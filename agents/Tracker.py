from maspy import *


class Tracker(Agent):
    def __init__(self, agent_name: str = "Tracker") -> None:
        super().__init__(agent_name)

    @pl(gain, Goal("generate_first_answer"), Belief())
    def answerFirstMessage(self, src, ):
        pass