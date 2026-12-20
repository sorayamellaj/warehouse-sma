import time

from src.knowledge import KnowledgeBase
from src.knowledge.build_ontology import GRID_PATH
from src.simulation import Simulator

kb = KnowledgeBase(GRID_PATH)

N, WAVES, SEED = 4, 5, 1
print(f"Grid 5x5, {N} robots, {WAVES} waves of orders, seed {SEED}")
print(f"{'scenario':10s} {'done':>5s} {'lost':>5s} {'deadlk':>6s} {'ticks':>6s} {'orders/h':>9s} {'deliv(s)':>9s} {'wait':>6s} {'iter':>5s} {'time':>6s}")
for scenario in ("selfish", "nash", "consensus", "optimum"):
    start = time.time()
    s = Simulator(kb, N, scenario, waves=WAVES, seed=SEED).run()
    print(f"{scenario:10s} {s['completed']:5d} {s['failed']:5d} {s['deadlocks']:6d} {s['ticks']:6d} "
          f"{s['throughput_per_hour']:9.2f} {s['mean_delivery_s']:9.1f} {s['mean_wait_ticks']:6.2f} "
          f"{s['mean_iterations']:5.1f} {time.time() - start:5.1f}s   (charged {s['charged']}, lost cmds {s['lost_commands']}, sync fixes {s['sync_fixes']})")