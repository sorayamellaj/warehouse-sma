import threading
import time
import uuid

from ..mqtt.message import Message
from .action import Action
from .utility_agent import UtilityAgent
from .utility_function import UtilityFunction


class ChargingStationAgent(UtilityAgent):
    """Charging station with k places per time slot. Contract Net Protocol:
    call for proposals -> robots bid (urgency of their battery) -> the best bids get the free places."""

    def __init__(self, station_id, kb, capacity=1, broker="localhost", port=1883):
        super().__init__(f"charger_{station_id}", UtilityFunction.from_params(kb.get_params()), kb, broker, port)
        self.station_id = station_id
        self.capacity = capacity   # k
        self.slots = {}            # charging slot -> list of robot ids (always <= k)
        self.bids = {}             # robot id -> bid, for the current call
        self._slot = None
        self._cfp_id = None
        self._lock = threading.Lock()

    def subscriptions(self):
        return [
            (f"warehouse/charger/{self.station_id}/bid", self.on_bid, 1),
            ("sma/agent/+/statut", self.on_status, 1),
        ]

    def start(self, timeout=3.0):
        super().start(timeout)
        self.publish_queue()  # replaces old retained data

    def on_bid(self, msg):
        with self._lock:
            if msg.req_id == self._cfp_id:
                self.bids[msg.source] = msg.value["bid"]

    def on_status(self, msg):
        """LWT: a robot is offline -> free its charging places."""
        if msg.value != "offline":
            return
        changed = False
        for robots in self.slots.values():
            if msg.source in robots:
                robots.remove(msg.source)
                changed = True
        if changed:
            self.publish_queue()

    def possible_actions(self):
        with self._lock:
            return [Action("award", ((self.station_id, self._slot),), target=r) for r in sorted(self.bids)]

    def evaluate(self, action):
        return self.bids[action.target]  # the most urgent robot first

    def act(self):
        robot = self.last_action.target
        self.slots.setdefault(self._slot, []).append(robot)
        with self._lock:
            del self.bids[robot]

    def run_auction(self, slot, timeout=1.0):
        """One call for proposals for a charging slot. Returns the list of winning robots."""
        free = self.capacity - len(self.slots.get(slot, []))
        if free <= 0:
            return []
        with self._lock:
            self._slot, self.bids, self._cfp_id = slot, {}, uuid.uuid4().hex[:8]
        self.mqtt.publish(f"warehouse/charger/{self.station_id}/cfp",
                          Message(self.id, {"slot": slot, "free_places": free}, {"slot": "time slot"},
                                  req_id=self._cfp_id), qos=1)
        time.sleep(timeout)
        winners = []
        for _ in range(free):
            self.last_action = self.decide()
            if self.last_action is None:
                break
            self.act()
            winners.append(self.last_action.target)
        self.publish_queue()
        return winners

    def publish_queue(self):
        value = {"station": self.station_id, "capacity": self.capacity,
                 "slots": {str(t): list(r) for t, r in sorted(self.slots.items())}}
        self.mqtt.publish(f"warehouse/charger/{self.station_id}/queue",
                          Message(self.id, value, {"slot": "time slot"}), qos=1, retain=True)