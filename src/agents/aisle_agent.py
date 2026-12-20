import time

from ..mqtt.message import Message
from .action import Action
from .utility_agent import UtilityAgent
from .utility_function import UtilityFunction


class AisleAgent(UtilityAgent):
    """Manages the reservations of one aisle segment: at most one robot per time slot.
    Its utility keeps the aisle conflict free: accepting a free slot is +1, a conflict is -1, rejecting is 0."""

    def __init__(self, segment_id, kb, broker="localhost", port=1883):
        super().__init__(f"aisle_{segment_id}", UtilityFunction.from_params(kb.get_params()), kb, broker, port)
        self.segment_id = segment_id
        self.reservations = {}   # slot -> robot id
        self.blocked = False     # True if a robot died inside this segment
        self.occupant = None     # robot currently inside the segment (from pose messages)
        self._request = None
        self._seen = set()       # req_id already processed (QoS 1 can deliver duplicates)

    def subscriptions(self):
        return [
            (f"warehouse/aisle/{self.segment_id}/request", self.on_request, 1),
            ("warehouse/agv/+/pose", self.on_pose, 0),
            ("sma/agent/+/statut", self.on_status, 1),
        ]

    def start(self):
        super().start()
        for _ in range(60):  # wait for the connection, then publish an empty table (replaces old retained data)
            if self.mqtt.connected:
                break
            time.sleep(0.05)
        self.publish_table()

    # ---- MQTT callbacks ----
    def on_request(self, msg):
        if msg.req_id in self._seen:
            return
        self._seen.add(msg.req_id)
        self._request = msg
        self.last_action = self.decide()
        self.act()

    def on_pose(self, msg):
        here = isinstance(msg.value, dict) and msg.value.get("segment") == self.segment_id
        if here:
            self.occupant = msg.source
        elif self.occupant == msg.source:
            self.occupant = None

    def on_status(self, msg):
        """LWT: a robot is offline -> release its reservations, block the segment if it died inside."""
        if msg.value != "offline":
            return
        robot = msg.source
        mine = [slot for slot, holder in self.reservations.items() if holder == robot]
        if not mine and self.occupant != robot:
            return
        for slot in mine:
            del self.reservations[slot]
        if self.occupant == robot:
            self.blocked = True
        self.publish_table()

    # ---- decision ----
    def possible_actions(self):
        v = self._request.value
        reservation = ((self.segment_id, v["slot"]),)
        robot = self._request.source
        if v.get("op", "reserve") == "release":
            return [Action("release", reservation, target=robot), Action("reject", reservation, target=robot)]
        return [Action("accept", reservation, target=robot), Action("reject", reservation, target=robot)]

    def evaluate(self, action):
        if action.kind == "reject":
            return 0.0
        slot = action.reservations[0][1]
        holder = self.reservations.get(slot)
        if action.kind == "accept":
            free = holder in (None, action.target)
            return 1.0 if free and not self.blocked and not self.kb.is_restricted(self.segment_id) else -1.0
        return 1.0 if holder == action.target else -1.0  # release

    def act(self):
        a, req = self.last_action, self._request
        slot = a.reservations[0][1]
        if a.kind == "accept":
            self.reservations[slot] = a.target
        elif a.kind == "release":
            self.reservations.pop(slot, None)
        last = {"req_id": req.req_id, "robot": req.source, "slot": slot, "accepted": a.kind != "reject"}
        self.publish_table(last)

    def publish_table(self, last=None):
        value = {
            "segment": self.segment_id,
            "table": {str(slot): robot for slot, robot in sorted(self.reservations.items())},
            "blocked": self.blocked,
            "last": last,
        }
        self.mqtt.publish(f"warehouse/aisle/{self.segment_id}/reservation",
                          Message(self.id, value, {"slot": "time slot"}), qos=1, retain=True)