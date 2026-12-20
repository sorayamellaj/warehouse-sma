import threading
import time

from ..mqtt.message import Message
from .action import Action
from .utility_agent import UtilityAgent
from .utility_function import UtilityFunction


class OrderAgent(UtilityAgent):
    """Represents one order. Publishes it, collects the robots' bids, and assigns it to the best bid."""

    def __init__(self, order_id, origin, destination, kb, priority="normal", broker="localhost", port=1883):
        super().__init__(f"order_{order_id}", UtilityFunction.from_params(kb.get_params()), kb, broker, port)
        self.order = {"id": order_id, "origin": origin, "destination": destination, "priority": priority}
        kb.register_order(order_id, priority)
        self.bids = {}        # robot id -> offered utility
        self.assigned = None  # robot id
        self._bids_lock = threading.Lock()

    def subscriptions(self):
        return [(f"warehouse/order/{self.order['id']}/bid", self.on_bid, 1)]

    def on_bid(self, msg):
        with self._bids_lock:
            self.bids[msg.source] = msg.value["utility"]

    def publish_order(self):
        self.mqtt.publish(f"warehouse/order/{self.order['id']}", Message(self.id, self.order), qos=1)

    def possible_actions(self):
        with self._bids_lock:
            return [Action("assign", target=robot) for robot in sorted(self.bids)]  # sorted: ties go to the smallest id

    def evaluate(self, action):
        return self.bids[action.target]  # the order wants the robot with the best utility

    def act(self):
        self.assigned = self.last_action.target
        value = {"robot": self.assigned, "order": self.order}
        self.mqtt.publish(f"warehouse/order/{self.order['id']}/assign", Message(self.id, value), qos=1, retain=True)

    def run_auction(self, timeout=1.0):
        """Publishes the order, waits for the bids, assigns the best robot. Returns its id (or None)."""
        self.publish_order()
        time.sleep(timeout)
        self.last_action = self.decide()
        if self.last_action is None:
            return None
        self.act()
        return self.assigned