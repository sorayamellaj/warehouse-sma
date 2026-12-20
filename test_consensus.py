import time

from src.agents import AGVAgent, AisleAgent
from src.consensus import ConsensusAlgorithm
from src.knowledge import KnowledgeBase

kb = KnowledgeBase()


def build():
    aisles = [AisleAgent(seg, kb) for seg in kb.get_layout().segments]
    for a in aisles:
        a.start()
    time.sleep(1)
    robots = [AGVAgent("agv1", kb, position="v0"), AGVAgent("agv2", kb, position="v3"),
              AGVAgent("agv3", kb, position="v1")]
    return aisles, robots


def start_and_assign(robots):
    for r in robots:
        r.start()
    time.sleep(1.5)
    robots[0].assign_order({"id": "o1", "origin": "v0", "destination": "v3", "priority": "express"})
    robots[1].assign_order({"id": "o2", "origin": "v3", "destination": "v0", "priority": "normal"})
    robots[2].assign_order({"id": "o3", "origin": "v1", "destination": "v4", "priority": "normal"})


def conflict_free(robots):
    seen = set()
    for r in robots:
        for res in (r.plan.reservations if r.plan else ()):
            if res in seen:
                return False
            seen.add(res)
    return True


def report(result, robots):
    print({k: v for k, v in result.items() if k != "plans"})
    for r in robots:
        print(" ", r.id, r.plan.reservations if r.plan else None)
    done = [r for r in robots if r.plan]
    print("  conflict free:", conflict_free(robots), "| total utility:", round(sum(r.evaluate(r.plan) for r in done), 2))


def stop_all(aisles, robots, skip=()):
    for a in aisles + [r for r in robots if r.id not in skip]:
        a.stop()
    time.sleep(0.5)


print("=== 1. Normal consensus (3 robots) ===")
aisles, robots = build()
start_and_assign(robots)
report(ConsensusAlgorithm(turn_timeout=5.0).coordinate(robots), robots)
stop_all(aisles, robots)

print("=== 2. One robot is alive but silent (skipped after the turn timeout) ===")
aisles, robots = build()
robots[1].on_turn = lambda msg: None   # agv2 never plays
start_and_assign(robots)
report(ConsensusAlgorithm(turn_timeout=1.0).coordinate(robots), robots)
stop_all(aisles, robots)

print("=== 3. One robot crashes before the consensus (LWT) ===")
aisles, robots = build()
start_and_assign(robots)
robots[2].crash()
time.sleep(1.5)
report(ConsensusAlgorithm(turn_timeout=5.0).coordinate(robots), robots)
print("  agv1 knows the failed agents:", sorted(robots[0].failed))
stop_all(aisles, robots, skip=("agv3",))