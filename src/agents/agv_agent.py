import threading
import uuid

from ..consensus.token import next_robot
from ..mqtt.message import Message
from .action import Action
from .utility_agent import UtilityAgent
from .utility_function import UtilityFunction


class AGVAgent(UtilityAgent):
    """Mobile robot. Chooses a route and time slots by maximizing U_r, then reserves them on the aisles."""

    BATTERY_PER_SEGMENT = 2.0  # % of battery used per segment

    def __init__(self, agent_id, kb, position, battery=100.0, broker="localhost", port=1883):
        super().__init__(agent_id, UtilityFunction.from_params(kb.get_params()), kb, broker, port)
        self.state.update({"position": position, "battery": battery, "slot": 0})
        self.order = None
        self.plan = None       # Action currently reserved
        self.tables = {}       # segment_id -> {slot: robot_id}, from the aisle agents
        self.blocked = set()   # segments blocked after a failure
        self.results = {}      # req_id -> accepted (True/False)
        self.charge_slots = {} # station_id -> charging slots awarded to this robot
        self._cond = threading.Condition()
        self._run = uuid.uuid4().hex[:6]
        self._counter = 0
        self.failed = set()           # agents known as offline (LWT)
        self.consensus_result = None  # last final token of the consensus
        self._run_id = None
        self._turn_seq = 0

    def subscriptions(self):
        return [
            (f"warehouse/agv/{self.id}/pose", self.on_observation, 0),
            ("warehouse/aisle/+/reservation", self.on_table, 1),
            ("warehouse/order/+", self.on_order, 1),
            ("warehouse/order/+/assign", self.on_assign, 1),
            ("warehouse/charger/+/cfp", self.on_cfp, 1),
            ("warehouse/charger/+/queue", self.on_queue, 1),
            ("warehouse/consensus/turn", self.on_turn, 1),
            ("sma/agent/+/statut", self.on_status, 1),
        ]

    def assign_order(self, order):
        """order = {"id", "origin", "destination", "priority"}. The KB gives alpha (express => higher)."""
        self.kb.register_order(order["id"], order.get("priority", "normal"))
        self.order = order
        self.utility_function = UtilityFunction.from_params(self.kb.get_params(order["id"]))
        self.plan = None

    # ---- orders: bid and assignment ----
    def on_order(self, msg):
        order = msg.value
        if self.order is not None:  # busy: no bid
            return
        self.kb.register_order(order["id"], order.get("priority", "normal"))
        utility = self.bid(order)
        if utility is not None:
            self.mqtt.publish(f"warehouse/order/{order['id']}/bid",
                              Message(self.id, {"utility": round(utility, 3)}, {"utility": "points"}), qos=1)

    def on_assign(self, msg):
        if msg.value["robot"] == self.id and self.order is None:
            self.assign_order(msg.value["order"])

    def bid(self, order):
        """Utility this robot would get by taking the order (None if it cannot do it)."""
        actions = self._actions_for(order)
        if not any(a.kind == "move" for a in actions):
            return None
        uf = UtilityFunction.from_params(self.kb.get_params(order["id"]))
        return max(uf.compute(self.state, a) for a in actions)

    # ---- charging: Contract Net ----
    def on_cfp(self, msg):
        """Bid = urgency of the battery: gamma * max(0, B_min - B). No bid if the battery is fine."""
        uf = self.utility_function
        bid = uf.gamma * max(0.0, uf.b_min - self.state["battery"])
        if bid <= 0:
            return
        station = msg.topic.split("/")[2]
        self.mqtt.publish(f"warehouse/charger/{station}/bid",
                          Message(self.id, {"slot": msg.value["slot"], "bid": round(bid, 3)},
                                  {"slot": "time slot", "bid": "points"}, req_id=msg.req_id), qos=1)

    def on_queue(self, msg):
        v = msg.value
        self.charge_slots[v["station"]] = sorted(int(t) for t, robots in v["slots"].items() if self.id in robots)

    # ---- knowledge of the other agents' reservations ----
    def on_table(self, msg):
        v = msg.value
        with self._cond:
            self.tables[v["segment"]] = {int(slot): robot for slot, robot in v["table"].items()}
            if v.get("blocked"):
                self.blocked.add(v["segment"])
            else:
                self.blocked.discard(v["segment"])
            last = v.get("last")
            if last and last["robot"] == self.id:
                self.results[last["req_id"]] = last["accepted"]
            self._cond.notify_all()

    def _holder(self, segment, slot):
        with self._cond:
            return self.tables.get(segment, {}).get(slot)
    
    def model(self, state, observation, last_action):
        """S_t = Model(S_(t-1), O_t, A_(t-1)): the pose message gives the node, the battery and the slot."""
        new_state = super().model(state, observation, last_action)
        if new_state.get("node"):
            new_state["position"] = new_state["node"]
        return new_state
    
    # ---- best response ----
    def possible_actions(self):
        if self.order is None:
            return []
        return self._actions_for(self.order)

    def _actions_for(self, order):
        layout = self.kb.get_layout()
        waypoints = [self.state["position"], order["origin"], order["destination"]]
        banned = set(self.kb.safety_zones) | self.blocked
        base = self._route(layout, waypoints, banned)
        if base is None:
            return [Action("wait", wait_time=1.0, target=order["id"])]
        routes = [base]
        for segment in dict.fromkeys(base):  # alternative routes avoiding one segment of the base route
            alt = self._route(layout, waypoints, banned | {segment})
            if alt is not None and alt not in routes:
                routes.append(alt)
        return [self._schedule(route, order) for route in routes]

    @staticmethod
    def _route(layout, waypoints, banned):
        route = []
        for src, dst in zip(waypoints, waypoints[1:]):
            leg = layout.shortest_path(src, dst, forbidden=banned)
            if leg is None:
                return None
            route += leg
        return route

    def _schedule(self, route, order):
        """Earliest free slot for each segment. Waiting for an occupied slot adds to T_attente."""
        t, wait, reservations = self.state["slot"], 0, []
        for segment in route:
            t += 1
            while self._holder(segment, t) not in (None, self.id):
                t += 1
                wait += 1
            reservations.append((segment, t))
        return Action("move", tuple(reservations), delivery_time=len(route), wait_time=wait,
                      battery_cost=len(route) * self.BATTERY_PER_SEGMENT, target=order["id"])

    def evaluate(self, action):
        return self.utility_function.compute(self.state, action)

    def best_response(self):
        with self._cond:
            return super().decide()

    # ---- reservation protocol ----
    def _send(self, segment, slot, op):
        self._counter += 1
        req_id = f"{self.id}-{self._run}-{self._counter}"
        self.mqtt.publish(f"warehouse/aisle/{segment}/request",
                          Message(self.id, {"segment": segment, "slot": slot, "op": op},
                                  {"segment": "id", "slot": "time slot"}, req_id=req_id), qos=1)
        return req_id

    def try_reserve(self, action, timeout=2.0):
        """Asks all new slots. All accepted -> release the old ones and keep the new plan.
        Otherwise roll back the accepted ones and keep the old plan."""
        old = set(self.plan.reservations) if self.plan else set()
        new = set(action.reservations)
        asked = {self._send(seg, slot, "reserve"): (seg, slot) for seg, slot in sorted(new - old)}
        with self._cond:
            self._cond.wait_for(lambda: all(r in self.results for r in asked), timeout)
        granted = [asked[r] for r in asked if self.results.get(r)]
        if len(granted) == len(asked):
            for seg, slot in sorted(old - new):
                self._send(seg, slot, "release")
            self.plan = action
            return True
        for seg, slot in granted:
            self._send(seg, slot, "release")
        return False

    def improve(self):
        """One step of the consensus: True if the robot found and reserved a strictly better plan."""
        best = self.best_response()
        if best is None or best.kind != "move":
            return False
        if self.plan is not None and self.evaluate(best) <= self.evaluate(self.plan) + 1e-9:
            return False
        return self.try_reserve(best)

    # ---- consensus: turn taking with a token ----
    def on_status(self, msg):
        """LWT: keeps the list of offline agents, so that the token skips them."""
        if msg.source == self.id:
            return
        if msg.value == "offline":
            self.failed.add(msg.source)
        elif msg.value == "online":
            self.failed.discard(msg.source)

    def on_turn(self, msg):
        v = msg.value
        if v["run"] != self._run_id:  # a new consensus starts
            self._run_id, self._turn_seq = v["run"], 0
        if v["seq"] <= self._turn_seq:  # old token or duplicate
            return
        self._turn_seq = v["seq"]
        if v.get("done"):
            self.consensus_result = v
        elif v["next"] == self.id:
            # play in another thread: improve() waits for MQTT answers, which this thread must deliver
            threading.Thread(target=self._play_turn, args=(v,), daemon=True).start()

    def _play_turn(self, v):
        improved = self.order is not None and self.improve()
        if self._turn_seq > v["seq"]:  # a newer token appeared meanwhile: this robot was skipped
            return
        active = [r for r in v["robots"] if r not in self.failed]
        no_improve = 0 if improved else v["no_improve"] + 1
        iterations = v["iterations"] + 1
        token = dict(v, seq=v["seq"] + 1, iterations=iterations, no_improve=no_improve,
                     improved=improved, last=self.id)
        if no_improve >= len(active):  # nobody can improve: equilibrium
            token.update(done=True, converged=True, next=None)
        elif iterations >= v["max_iterations"]:
            token.update(done=True, converged=False, next=None)
        else:
            token["next"] = next_robot(v["robots"], self.failed, self.id)
        self.mqtt.publish("warehouse/consensus/turn", Message(self.id, token), qos=1)


    # ---- end of the decision cycle ----
    def decide(self):
        """Final decision (after the consensus): the reserved plan."""
        return self.plan or Action("wait", wait_time=1.0)

    def act(self):
        if self.last_action.kind == "move":
            value = {"kind": "move", "route": [list(r) for r in self.last_action.reservations]}
        else:
            value = {"kind": "wait"}
        self.mqtt.publish(f"warehouse/agv/{self.id}/cmd", Message(self.id, value), qos=1)