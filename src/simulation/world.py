import threading
import time
from dataclasses import dataclass, field

from ..agents.devices import Actuator, Sensor
from ..mqtt.mqtt_client import MqttClient


@dataclass
class RobotBody:
    """Physical state of a robot (what the robot really does, whatever its agent believes)."""
    id: str
    node: str
    battery: float
    route: list = field(default_factory=list)  # [(segment, planned slot)]
    idx: int = 0
    status: str = "idle"        # idle, moving, stuck, done, failed, dead
    segment: str = None         # aisle where the robot is stuck or dead
    start_tick: int = 0
    end_tick: int = None
    pending: list = None        # route received by MQTT (None = "wait" command)
    received: bool = False


class World:
    """Physical layer of the simulation, tick by tick (1 tick = 1 time slot).

    It talks to the agents only through MQTT: each robot has a hardware client with an Actuator
    (receives warehouse/agv/{id}/cmd, publishes warehouse/agv/{id}/state) and a Sensor
    (publishes warehouse/agv/{id}/pose).

    Rules: an aisle holds one robot at a time and crossing it takes one tick. A robot enters the next aisle of its
    route when its planned slot is reached. If several robots want the same aisle in the same tick:
    same direction = the first one (smallest id) enters and the others wait; opposite directions = deadlock
    (both are stuck in the aisle, a human must free them after a recovery delay)."""

    def __init__(self, layout, battery_per_segment=2.0, broker="localhost", port=1883):
        self.layout = layout
        self.bps = battery_per_segment
        self.broker, self.port = broker, port
        self.tick = 0
        self.bodies = {}
        self.hw = {}          # robot id -> (mqtt client, sensor, actuator)
        self.occupied = {}    # segment -> robots stuck or dead inside
        self.deadlocks = 0
        self.recoveries = 0
        self._lock = threading.Lock()

    # ---- robots and MQTT hardware ----
    def add_robot(self, rid, node, battery=100.0):
        body = RobotBody(rid, node, battery)
        mqtt = MqttClient(f"{rid}_hw", self.broker, self.port)
        sensor = Sensor(rid, f"warehouse/agv/{rid}/pose", mqtt, lambda b=body: self._pose(b),
                        {"battery": "%", "slot": "time slot"}, qos=0)
        actuator = Actuator(rid, f"warehouse/agv/{rid}/cmd", f"warehouse/agv/{rid}/state", mqtt,
                            lambda value, b=body: self._on_command(b, value),
                            lambda b=body: {"status": b.status, "node": b.node})
        mqtt.connect()
        deadline = time.time() + 3.0
        while not mqtt.connected and time.time() < deadline:
            time.sleep(0.02)
        self.bodies[rid] = body
        self.hw[rid] = (mqtt, sensor, actuator)

    def _pose(self, b):
        return {"node": None if b.segment else b.node, "segment": b.segment,
                "battery": round(b.battery, 1), "slot": self.tick}

    def _on_command(self, b, value):
        with self._lock:
            b.pending = [(seg, int(slot)) for seg, slot in value["route"]] if value.get("kind") == "move" else None
            b.received = True

    def wait_for_commands(self, rids, timeout=5.0):
        """Waits until every robot has received its command through the broker. Returns the missing ones."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if all(self.bodies[r].received for r in rids):
                return []
            time.sleep(0.01)
        return [r for r in rids if not self.bodies[r].received]

    def publish_pose(self, rid):
        self.hw[rid][1].publish()

    def close(self):
        for mqtt, _, _ in self.hw.values():
            if mqtt.connected:
                mqtt.disconnect()

    # ---- robot control ----
    def recharge(self, rid, node):
        b = self.bodies[rid]
        b.battery, b.node, b.segment, b.status = 100.0, node, None, "idle"
        self.publish_pose(rid)

    def kill(self, rid, segment):
        """The robot stops for good in the middle of an aisle: the aisle is blocked."""
        b = self.bodies[rid]
        b.status, b.segment = "dead", segment
        self.occupied[segment] = [rid]
        self.publish_pose(rid)

    def begin_wave(self, rids):
        for rid in rids:
            b = self.bodies[rid]
            b.received = False
            b.start_tick, b.end_tick, b.idx = self.tick, None, 0
            b.route = list(b.pending) if b.pending is not None else []
            b.status = "moving" if b.pending is not None else "idle"
            if b.status == "moving" and not b.route:
                b.status, b.end_tick = "done", self.tick
            b.pending = None

    # ---- physics ----
    def _tick(self, rids):
        self.tick += 1
        t = self.tick
        attempts = {}
        for rid in rids:
            b = self.bodies[rid]
            if b.status != "moving":
                continue
            seg, planned = b.route[b.idx]
            if planned > t or seg in self.occupied:
                continue
            u, v = self.layout.segments[seg]
            attempts.setdefault(seg, []).append((rid, v if b.node == u else u))
        moved = []
        for seg in sorted(attempts):
            group = sorted(attempts[seg])
            if len({to for _, to in group}) > 1:  # opposite directions in a narrow aisle: deadlock
                self.deadlocks += 1
                first = {}
                for rid, to in group:
                    first.setdefault(to, rid)
                for rid in first.values():
                    self.bodies[rid].status, self.bodies[rid].segment = "stuck", seg
                self.occupied[seg] = list(first.values())
                moved += list(first.values())
            else:
                rid, to = group[0]
                b = self.bodies[rid]
                b.node, b.idx, b.battery = to, b.idx + 1, max(0.0, b.battery - self.bps)
                if b.idx == len(b.route):
                    b.status, b.end_tick = "done", t
                moved.append(rid)
        for rid in moved:
            self.publish_pose(rid)
        return len([r for r in moved if self.bodies[r].status != "stuck"])

    def run_wave(self, rids, recovery_ticks=15, max_ticks=400):
        """Runs the tick loop until every robot of the wave is done or has been recovered/abandoned."""
        start, deadlocks_before = self.tick, self.deadlocks
        while True:
            unfinished = [r for r in rids if self.bodies[r].status in ("moving", "stuck")]
            if not unfinished:
                break
            entered = self._tick(rids)
            unfinished = [r for r in rids if self.bodies[r].status in ("moving", "stuck")]
            waiting = any(self.bodies[r].status == "moving" and self.bodies[r].route[self.bodies[r].idx][1] > self.tick
                          for r in unfinished)
            if unfinished and (self.tick - start > max_ticks or (entered == 0 and not waiting)):
                stuck = [r for r in unfinished if self.bodies[r].status == "stuck"]
                for r in unfinished:  # deadlocked robots are freed by a human (penalty), the others give up
                    b = self.bodies[r]
                    if b.status == "stuck":
                        self.occupied.pop(b.segment, None)
                        b.segment = None
                    b.status = "failed"
                if stuck:
                    self.tick += recovery_ticks
                    self.recoveries += 1
                break
        return {
            "deadlocks": self.deadlocks - deadlocks_before,
            "ticks": self.tick - start,
            "robots": {r: {"status": self.bodies[r].status,
                           "time": (self.bodies[r].end_tick - self.bodies[r].start_tick
                                    if self.bodies[r].end_tick is not None else None),
                           "segments": len(self.bodies[r].route)} for r in rids},
        }