import random
import time

from ..agents import AGVAgent, AisleAgent, ChargingStationAgent
from ..consensus import ConsensusAlgorithm
from ..game import CentralizedOptimum, Game, NashEquilibrium, SelfishNavigation
from .world import World

SCENARIOS = {"selfish": SelfishNavigation, "nash": NashEquilibrium, "optimum": CentralizedOptimum}


class Simulator:
    """Runs one scenario (selfish, nash, consensus or optimum) for several waves of orders.

    Each wave: robots with a low battery are served by the charging stations (Contract Net), every other robot
    gets one order, the scenario computes the plans, the plans are sent to the robots through MQTT, and the
    World executes them tick by tick. The orders are generated from the seed only, so every scenario receives
    exactly the same orders."""

    def __init__(self, kb, n_robots, scenario, waves=10, seed=0, slot_seconds=10.0, charge_capacity=1,
                 kill_wave=None, max_wait=4, broker="localhost", port=1883):
        self.kb, self.n, self.scenario, self.waves, self.seed = kb, n_robots, scenario, waves, seed
        self.slot_seconds, self.charge_capacity, self.kill_wave, self.max_wait = slot_seconds, charge_capacity, kill_wave, max_wait
        self.broker, self.port = broker, port
        self.layout = kb.get_layout()
        self.agents, self.aisles, self.stations = [], [], {}
        self.dead, self.blocked = set(), set()
        self.world = None
        self.records = []
        self.sync_fixes = 0

    # ---- set up and tear down ----
    def _setup(self):
        rnd = random.Random(self.seed)
        spots = sorted(n for n, k in self.layout.nodes.items() if k in ("Intersection", "Shelf"))
        self.world = World(self.layout, broker=self.broker, port=self.port)
        if self.scenario == "consensus":  # the aisle agents hold the reservations
            self.aisles = [AisleAgent(s, self.kb, self.broker, self.port) for s in sorted(self.layout.segments)]
            for a in self.aisles:
                a.start()
            time.sleep(1.0)
        for node in self.layout.nodes_of_kind("ChargingStation"):
            station = ChargingStationAgent(node, self.kb, self.charge_capacity, self.broker, self.port)
            station.start()
            self.stations[node] = station
        for i, node in enumerate(rnd.sample(spots, self.n)):
            rid, battery = f"agv{i + 1:02d}", float(rnd.randint(40, 100))
            agent = AGVAgent(rid, self.kb, node, battery, self.broker, self.port)
            agent.start()
            self.agents.append(agent)
            self.world.add_robot(rid, node, battery)
        time.sleep(1.0)

    def _teardown(self):
        for a in self.agents + self.aisles + list(self.stations.values()):
            if a.id not in self.dead:
                a.stop()
        self.world.close()
        time.sleep(0.3)

    # ---- one wave ----
    def _orders(self, wave):
        rnd = random.Random(self.seed * 1000 + wave)
        shelves, packs = self.layout.nodes_of_kind("Shelf"), self.layout.nodes_of_kind("PackingStation")
        return [{"id": f"o{wave}_{i}", "origin": rnd.choice(shelves), "destination": rnd.choice(packs),
                 "priority": "express" if rnd.random() < 0.2 else "normal"} for i in range(self.n)]

    def _sync(self):
        """The agents learn their pose through MQTT (observation O_t), then the truth of the World is enforced."""
        alive = [a for a in self.agents if a.id not in self.dead]
        for a in alive:
            self.world.publish_pose(a.id)
        time.sleep(0.2)
        for a in alive:
            a.perceive()
            a.update_state()
            body = self.world.bodies[a.id]
            if a.state.get("position") != body.node or a.state.get("battery") != round(body.battery, 1):
                self.sync_fixes += 1
            a.state.update(position=body.node, battery=body.battery, slot=self.world.tick)

    def _kill(self):
        victim = next(a for a in self.agents if a.id not in self.dead)
        rnd = random.Random(self.seed + 7)
        _, segment = rnd.choice(sorted(self.layout.neighbors(victim.state["position"])))
        self.world.kill(victim.id, segment)
        time.sleep(0.4)
        victim.crash()  # the broker publishes its Last Will
        self.dead.add(victim.id)
        self.blocked.add(segment)
        time.sleep(1.0)

    def _charging_phase(self, wave):
        charged = set()
        b_min = self.kb.get_params()["b_min"]
        for node, station in self.stations.items():
            if not any(a.state["battery"] < b_min for a in self.agents if a.id not in self.dead | charged):
                continue
            for rid in station.run_auction(slot=wave, timeout=0.3):
                agent = next(a for a in self.agents if a.id == rid)
                agent.state.update(battery=100.0, position=node)
                self.world.recharge(rid, node)  # simplification: the robot is moved to the station
                charged.add(rid)
        return charged

    def _plan(self, active):
        if self.scenario == "consensus":
            result = ConsensusAlgorithm(turn_timeout=5.0).coordinate(active)
            game = Game(self.kb, active, blocked=self.blocked, build=False)
            return {**game.evaluate(result["profile"]), "iterations": result["iterations"], "skips": result["skips"]}
        for max_wait in (self.max_wait, self.max_wait + 2, self.max_wait + 4):  # more waiting room if infeasible
            game = Game(self.kb, active, max_wait=max_wait, blocked=self.blocked)
            result = game.run(SCENARIOS[self.scenario]())
            if result.get("feasible", True):
                break
        for a in active:
            a.plan = result["profile"].get(a.id)
        return {k: result[k] for k in ("welfare", "jain", "conflicts", "total_wait", "iterations") if k in result}

    def _wave(self, wave):
        if self.kill_wave == wave:
            self._kill()
        self._sync()
        charged = self._charging_phase(wave)
        orders = self._orders(wave)
        alive = [a for a in self.agents if a.id not in self.dead]
        active = []
        for a, order in zip(self.agents, orders):
            if a.id in self.dead or a.id in charged:
                continue
            a.state["slot"] = self.world.tick
            a.assign_order(order)
            active.append(a)
        plan_metrics = self._plan(active)
        ids = [a.id for a in active]
        for a in active:  # the plans go to the robots through the broker
            a.last_action = a.decide()
            a.act()
        missing = self.world.wait_for_commands(ids)
        self.world.begin_wave(ids)
        run = self.world.run_wave(ids)
        done = [r for r in run["robots"].values() if r["status"] == "done" and r["time"] is not None]
        self.records.append({
            "wave": wave, "robots": len(ids), "charged": len(charged), "completed": len(done),
            "failed": len(ids) - len(done), "deadlocks": run["deadlocks"], "ticks": run["ticks"],
            "delivery_ticks": [r["time"] for r in done],
            "actual_wait": sum(r["time"] - r["segments"] for r in done), "lost_commands": len(missing),
            "low_battery": sum(1 for a in alive if a.state["battery"] < self.kb.get_params()["b_min"]),
            **plan_metrics,
        })

    # ---- run and summary ----
    def run(self):
        self._setup()
        try:
            for wave in range(self.waves):
                self._wave(wave)
        finally:
            self._teardown()
        return self.summary()

    def summary(self):
        recs = self.records
        completed = sum(r["completed"] for r in recs)
        ticks = self.world.tick
        times = [t for r in recs for t in r["delivery_ticks"]]
        mean = lambda xs: round(sum(xs) / len(xs), 3) if xs else 0.0
        return {
            "scenario": self.scenario, "robots": self.n, "waves": self.waves, "seed": self.seed,
            "completed": completed, "failed": sum(r["failed"] for r in recs),
            "deadlocks": sum(r["deadlocks"] for r in recs), "ticks": ticks,
            "throughput_per_hour": round(completed / (ticks * self.slot_seconds / 3600), 2) if ticks else 0.0,
            "mean_delivery_s": round(mean(times) * self.slot_seconds, 1),
            "mean_wait_ticks": round(sum(r["actual_wait"] for r in recs) / completed, 3) if completed else 0.0,
            "mean_iterations": mean([r["iterations"] for r in recs if "iterations" in r]),
            "mean_jain": mean([r["jain"] for r in recs if "jain" in r]),
            "conflicts": sum(r.get("conflicts", 0) for r in recs),
            "charged": sum(r["charged"] for r in recs), "lost_commands": sum(r["lost_commands"] for r in recs),
            "sync_fixes": self.sync_fixes, "records": recs,
        }