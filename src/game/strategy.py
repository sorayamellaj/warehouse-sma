from abc import ABC, abstractmethod


class CoordinationStrategy(ABC):
    """Strategy pattern: one class per scenario (selfish, Nash, consensus, centralized optimum)."""

    name = "strategy"

    @abstractmethod
    def coordinate(self, agents, game):
        """Returns a dict with at least "profile": {robot_id: Action}, the plan of each robot."""