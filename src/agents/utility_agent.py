from abc import abstractmethod

from .agent import Agent


class UtilityAgent(Agent):
    """Agent that picks the action maximizing its utility: a* = argmax U(a)."""

    def __init__(self, agent_id, utility_function, kb, broker="localhost", port=1883):
        super().__init__(agent_id, broker, port)
        self.utility_function = utility_function
        self.kb = kb

    def possible_actions(self):
        return []

    @abstractmethod
    def evaluate(self, action):
        """Utility of an action."""

    def decide(self):
        actions = self.possible_actions()
        if not actions:
            return None
        return max(actions, key=self.evaluate)  # ties: first action wins (deterministic)