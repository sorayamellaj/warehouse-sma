import random
import time
from collections import Counter

from src.agents import AGVAgent, AisleAgent
from src.consensus import ConsensusAlgorithm
from src.game import CentralizedOptimum, Game, NashEquilibrium, SelfishNavigation
from src.knowledge import KnowledgeBase

kb = KnowledgeBase()

# Same 3 robots as test_consensus.py (agents are created but not connected: the first 3 strategies need no broker)
robots = [AGVAgent("agv1", kb, position="v0"), AGVAgent("agv2", kb, position="v3"), AGVAgent("agv3", kb, position="v1")]
robots[0].assign_order({"id": "o1", "origin": "v0", "destination": "v3", "priority": "express"})
robots[1].assign_order({"id": "o2", "origin": "v3", "destination": "v0", "priority": "normal"})
robots[2].assign_order({"id": "o3", "origin": "v1", "destination": "v4", "priority": "normal"})
game = Game(kb, robots, max_wait=4)

results = {}
for strategy in (SelfishNavigation(), NashEquilibrium(), CentralizedOptimum()):
    results[strategy.name] = game.run(strategy)

# Scenario 3 needs the broker: aisles + robots started, then the consensus
aisles = [AisleAgent(seg, kb) for seg in kb.get_layout().segments]
for a in aisles:
    a.start()
time.sleep(1)
for r in robots:
    r.start()
time.sleep(1.5)
results["consensus"] = game.run(ConsensusAlgorithm(turn_timeout=5.0))
for a in aisles + robots:
    a.stop()

print(f"{'scenario':10s} {'welfare':>8s} {'jain':>6s} {'conflicts':>9s} {'wait':>5s}  iterations")
for name in ("selfish", "nash", "consensus", "optimum"):
    r = results[name]
    print(f"{name:10s} {r['welfare']:8.2f} {r['jain']:6.3f} {r['conflicts']:9d} {r['total_wait']:5.1f}  {r.get('iterations', '-')}")
nash, opt = results["nash"]["profile"], results["optimum"]["profile"]
print("PoA (optimum / Nash) =", round(game.price_of_anarchy(nash, opt), 4), "| optimum exact:", results["optimum"]["exact"])

# Check of the exact potential: for any unilateral deviation, delta(potential) = delta(utility of the deviator)
random.seed(1)
ok = True
for _ in range(300):
    profile = {pid: random.choice(game.strategies(pid)) for pid in game.ids}
    pid = random.choice(game.ids)
    new = random.choice(game.strategies(pid))
    before = game.utility(pid, profile[pid], game.loads(profile) - Counter(profile[pid].reservations))
    after = game.utility(pid, new, game.loads(profile) - Counter(profile[pid].reservations))
    other = dict(profile)
    other[pid] = new
    ok &= abs((game.potential(other) - game.potential(profile)) - (after - before)) < 1e-9
print("exact potential on 300 random deviations:", ok)