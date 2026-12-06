from maspy import *

class Communicator(Agent):
    def __init__(self, agent_name: str = "Communicator") -> None:
        super().__init__(agent_name)

    @pl(gain, Belief("Message_received", str), Belief("messages", Any))
    def message_received(self,src, text, messages):
        if len(messages) < 2: 
            self.add(Goal("start_knowledge_graph"))
            self.send("Tracker", achieve, Goal("generate_first_answer"))
        self.createMessage(text,"User")

    @pl(gain, Belief("UI_started"))
    def initialize_system(self,src):
        self.add(Goal("prepare_welcoming_message"))

    @pl(gain, Goal("prepare_welcoming_message"), Belief("messages", []))
    def prepare_welcoming_message(self, src) -> None:
        text = "Olá! Vamos começar."
        print(text)
        #call llm
        self.createMessage(text,"System")
        #liberar chat para o usuario

    @pl(gain, Goal("start_knowledge_graph"))
    def start_knowledge_graph(self, src) -> None:
        #call llm to retrieve json with concepts and relations
        graph_obj = {
            "concepts": [
                {
                "id": "c1",
                "label": "fotossíntese",
                "mastery": 0,
                "confidence": 0.85,
                "importance": 0.9
                },
                {
                "id": "c2",
                "label": "luz solar",
                "mastery": 0,
                "confidence": 0.95,
                "importance": 0.8
                },
                {
                "id": "c3",
                "label": "glicose",
                "mastery": 0,
                "confidence": 0.6,
                "importance": 0.85
                }
            ],
            "relations": [
                {
                "id": "r1",
                "type": "usa_como_fonte_de_energia",
                "concept_a_id": "c1",
                "concept_b_id": "c2",
                "mastery": 0,
                "confidence": 0.8,
                "importance": 0.9
                },
                {
                "id": "r2",
                "type": "produz",
                "concept_a_id": "c1",
                "concept_b_id": "c3",
                "mastery": 0,
                "confidence": 0.7,
                "importance": 0.85
                }
            ]
        }

        concepts = graph_obj["concepts"]

        for concept in concepts:
            self.createConcept(concept)

        relations = graph_obj["relations"]

        for relation in relations:
            self.createRelation(relation)



    @pl(gain, Belief("returned_message", Any))
    def send_returned_message(self, src, content) -> None:
        # TODO: encaminhar a resposta retornada para a UI/usuário.
        pass

    @pl(gain, Belief("objective_updated", Any))
    def update_ui(self, src, objective) -> None:
        # TODO: notificar a UI sobre a mudança do objetivo.
        pass
