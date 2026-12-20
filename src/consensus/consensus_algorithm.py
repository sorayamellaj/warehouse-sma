import threading
import time
import uuid

from ..game.strategy import CoordinationStrategy
from ..mqtt.message import Message
from ..mqtt.mqtt_client import MqttClient
from .token import next_robot

TURN_TOPIC = "warehouse/consensus/turn"


class ConsensusAlgorithm(CoordinationStrategy):
    """Starts and supervises the distributed turn taking of the robots.

    The decisions are taken by the robots (AGVAgent.improve), one at a time, when they hold the token
    {run, seq, robots, next, iterations, no_improve, improved, last, done, converged} published on
    warehouse/consensus/turn. This class publishes the first token, then only watches the topic:
    if the robot 'next' does not answer within turn_timeout, it is skipped (token recovery)."""
    name = "consensus"
    def __init__(self, max_iterations=50, turn_timeout=5.0, timeout=120.0, broker="localhost", port=1883):
        self.max_iterations = max_iterations  # maximum number of turns played
        self.turn_timeout = turn_timeout      # maximum delay for one robot to play its turn
        self.timeout = timeout                # maximum delay for the whole consensus
        self.broker = broker
        self.port = port
        self.round = 0                # turns played so far
        self.no_improve_count = 0     # consecutive turns without improvement
        self.skips = 0                # robots skipped because they did not answer
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._token = None
        self._last_time = 0.0
        self._failed = set()
        self._run = None
        self._mqtt = None

    # ---- strategy interface ----
    def coordinate(self, agents, game=None):
        """Runs the consensus among the robots. Returns a dict with the result and the metrics."""
        robots = sorted(a.id for a in agents)
        self._run = uuid.uuid4().hex[:8]
        self._done, self._token, self._failed, self.skips = threading.Event(), None, set(), 0
        self._mqtt = MqttClient("consensus_monitor", self.broker, self.port)
        self._mqtt.subscribe(TURN_TOPIC, self.on_turn, qos=1)
        self._mqtt.subscribe("sma/agent/+/statut", self.on_status, qos=1)
        self._mqtt.connect()
        deadline = time.time() + 3.0
        while not self._mqtt.connected and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.3)  # let the subscriptions settle (the retained statuses arrive)

        start = time.time()
        self._send({"run": self._run, "seq": 1, "robots": robots,
                    "next": next_robot(robots, self._failed, None),
                    "iterations": 0, "no_improve": 0, "improved": False, "last": None,
                    "max_iterations": self.max_iterations, "done": False, "converged": False})
        reason = self._supervise(start)
        result = {
            "converged": self.has_converged(),
            "reason": reason,
            "iterations": self._token["iterations"],
            "skips": self.skips,
            "elapsed": round(time.time() - start, 3),
            "profile": {a.id: a.plan for a in agents if a.plan},
        }
        self._mqtt.disconnect()
        return result

    def has_converged(self):
        return self._done.is_set() and bool(self._token and self._token["converged"])

    # ---- MQTT callbacks ----
    def on_turn(self, msg):
        if msg.value.get("run") == self._run:
            self._set_token(msg.value)

    def on_status(self, msg):
        if msg.value == "offline":
            self._failed.add(msg.source)
        elif msg.value == "online":
            self._failed.discard(msg.source)

    # ---- supervision ----
    def _set_token(self, token):
        with self._lock:
            if self._token is not None and token["seq"] <= self._token["seq"]:
                return False  # old token or duplicate
            self._token = token
            self._last_time = time.time()
            self.round = token["iterations"]
            self.no_improve_count = token["no_improve"]
            if token.get("done"):
                self._done.set()
            return True

    def _send(self, token):
        self._set_token(token)
        self._mqtt.publish(TURN_TOPIC, Message("consensus_monitor", token), qos=1)

    def _supervise(self, start):
        while not self._done.wait(0.1):
            now = time.time()
            if now - start > self.timeout:
                self._send(dict(self._token, seq=self._token["seq"] + 1, next=None, done=True, converged=False))
                return "timeout"
            if now - self._last_time > self.turn_timeout:
                self._skip()
        return "equilibrium" if self._token["converged"] else "max_iterations"

    def _skip(self):
        """The robot 'next' did not play in time: give the token to the next one."""
        v = self._token
        self.skips += 1
        no_improve = v["no_improve"] + 1
        active = [r for r in v["robots"] if r not in self._failed]
        token = dict(v, seq=v["seq"] + 1, no_improve=no_improve, improved=False, last=None)
        if no_improve >= len(active):
            token.update(done=True, converged=True, next=None)
        else:
            token["next"] = next_robot(v["robots"], self._failed, v["next"])
        self._send(token)