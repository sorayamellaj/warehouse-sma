"""Experiments of the article. From the repo root:
    python experiments/run_experiments.py            full run (results in results/)
    python experiments/run_experiments.py --quick    small run, to check that everything works
Needs the MQTT broker (Mosquitto) on localhost:1883 and the grid ontology (see README)."""
import argparse
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from src.agents import AGVAgent
from src.game import CentralizedOptimum, Game, NashEquilibrium, SelfishNavigation
from src.knowledge import KnowledgeBase
from src.knowledge.build_ontology import GRID_PATH
from src.simulation import Simulator

RESULTS = ROOT / "results"
SCENARIOS = ("selfish", "nash", "consensus", "optimum")
COLORS = {"selfish": "tab:red", "nash": "tab:orange", "consensus": "tab:green", "optimum": "tab:blue"}


def run_sweep(kb, sizes, waves, seeds):
    """Dynamic simulation: 4 scenarios x number of robots x seeds. Gives RQ2 (iterations), RQ3 (throughput), RQ4 (deadlocks)."""
    rows = []
    for n in sizes:
        for seed in seeds:
            for scenario in SCENARIOS:
                s = Simulator(kb, n, scenario, waves=waves, seed=seed).run()
                rows.append({k: v for k, v in s.items() if k != "records"})
                print(f"  N={n:2d} seed={seed} {scenario:9s} done={s['completed']:3d} lost={s['failed']:3d} "
                      f"deadlocks={s['deadlocks']:2d} orders/h={s['throughput_per_hour']:7.2f} iterations={s['mean_iterations']}")
    return pd.DataFrame(rows)


def run_poa(kb, sizes, instances, max_wait=6):
    """Static game: price of anarchy on random instances (RQ1). No broker needed."""
    layout = kb.get_layout()
    spots = sorted(n for n, k in layout.nodes.items() if k in ("Intersection", "Shelf"))
    shelves, packs = layout.nodes_of_kind("Shelf"), layout.nodes_of_kind("PackingStation")
    rows = []
    for n in sizes:
        for seed in range(instances):
            rnd = random.Random(seed * 100 + n)
            agents = []
            for i, node in enumerate(rnd.sample(spots, n)):
                agent = AGVAgent(f"agv{i + 1:02d}", kb, node, float(rnd.randint(40, 100)))
                agent.assign_order({"id": f"p{n}_{seed}_{i}", "origin": rnd.choice(shelves),
                                    "destination": rnd.choice(packs),
                                    "priority": "express" if rnd.random() < 0.2 else "normal"})
                agents.append(agent)
            game = Game(kb, agents, max_wait=max_wait)
            res = {name: game.run(cls()) for name, cls in
                   (("selfish", SelfishNavigation), ("nash", NashEquilibrium), ("optimum", CentralizedOptimum))}
            if not res["optimum"]["profile"]:
                continue  # no feasible optimum within max_wait
            rows.append({
                "robots": n, "seed": seed,
                "poa": game.price_of_anarchy(res["nash"]["profile"], res["optimum"]["profile"]),
                "poa_selfish": res["optimum"]["welfare"] / res["selfish"]["welfare"],
                "jain_nash": res["nash"]["jain"], "jain_optimum": res["optimum"]["jain"],
                "conflicts_nash": res["nash"]["conflicts"], "optimum_exact": res["optimum"]["exact"],
            })
    return pd.DataFrame(rows)


def run_failure(kb, n, waves, seeds, kill_wave=2):
    """A robot stops for good in the middle of an aisle at the start of wave kill_wave (RQ2)."""
    rows = []
    for seed in seeds:
        for scenario in ("selfish", "consensus"):
            for kill in (None, kill_wave):
                s = Simulator(kb, n, scenario, waves=waves, seed=seed, kill_wave=kill).run()
                rows.append({"scenario": scenario, "failure": kill is not None, "seed": seed,
                             **{k: v for k, v in s.items() if k != "records"}})
                print(f"  {scenario:9s} failure={kill is not None!s:5s} seed={seed} done={s['completed']:3d} "
                      f"lost={s['failed']:3d} deadlocks={s['deadlocks']:2d} orders/h={s['throughput_per_hour']:7.2f}")
    return pd.DataFrame(rows)


def line_plot(df, y, ylabel, title, name, scenarios=SCENARIOS):
    plt.figure(figsize=(5, 3.4))
    for sc in scenarios:
        g = df[df.scenario == sc].groupby("robots")[y].agg(["mean", "std"]).fillna(0)
        plt.errorbar(g.index, g["mean"], yerr=g["std"], marker="o", capsize=3, label=sc, color=COLORS[sc])
    plt.xlabel("number of robots")
    plt.ylabel(ylabel)
    plt.title(title)
    plt.grid(alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS / f"{name}.png", dpi=200)
    plt.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="small run to check that everything works")
    args = parser.parse_args()
    if args.quick:
        sizes, waves, seeds, poa_sizes, instances, fail_n, fail_waves = (3, 5), 3, (1,), (3, 4), 5, 4, 4
    else:
        sizes, waves, seeds, poa_sizes, instances, fail_n, fail_waves = (2, 4, 6, 8), 6, (1, 2, 3), (3, 4, 5), 20, 5, 6
    RESULTS.mkdir(exist_ok=True)
    kb = KnowledgeBase(GRID_PATH)
    start = time.time()

    print("1/3 Price of anarchy (static game)")
    poa = run_poa(kb, poa_sizes, instances)
    poa.to_csv(RESULTS / "poa.csv", index=False)
    print(poa.groupby("robots")[["poa", "poa_selfish", "jain_nash", "jain_optimum", "conflicts_nash", "optimum_exact"]].mean().round(4).to_string())
    g = poa.groupby("robots")["poa"].agg(["mean", "std"]).fillna(0)
    g2 = poa.groupby("robots")["poa_selfish"].agg(["mean", "std"]).fillna(0)
    plt.figure(figsize=(5, 3.4))
    plt.errorbar(g.index, g["mean"], yerr=g["std"], marker="o", capsize=3, label="Nash", color=COLORS["nash"])
    plt.errorbar(g2.index, g2["mean"], yerr=g2["std"], marker="s", capsize=3, label="selfish", color=COLORS["selfish"])
    plt.axhline(1.0, color="gray", lw=0.8)
    plt.xlabel("number of robots")
    plt.ylabel("welfare(optimum) / welfare")
    plt.title("Price of anarchy")
    plt.grid(alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(RESULTS / "poa.png", dpi=200)
    plt.close()

    print("2/3 Simulation sweep (4 scenarios)")
    sweep = run_sweep(kb, sizes, waves, seeds)
    sweep.to_csv(RESULTS / "sweep.csv", index=False)
    cols = ["completed", "failed", "deadlocks", "throughput_per_hour", "mean_delivery_s", "mean_wait_ticks", "mean_iterations", "mean_jain"]
    print(sweep.groupby(["robots", "scenario"])[cols].mean().round(2).to_string())
    line_plot(sweep, "throughput_per_hour", "orders per hour", "Throughput", "throughput_vs_robots")
    line_plot(sweep, "deadlocks", "deadlocks (total)", "Deadlocks", "deadlocks_vs_robots")
    line_plot(sweep, "mean_wait_ticks", "wait per order (time slots)", "Waiting time", "wait_vs_robots")
    line_plot(sweep, "mean_iterations", "iterations per wave", "Convergence of the consensus", "iterations_vs_robots",
              scenarios=("consensus",))

    print("3/3 Robot stopped in an aisle")
    fail = run_failure(kb, fail_n, fail_waves, seeds)
    fail.to_csv(RESULTS / "failure.csv", index=False)
    print(fail.groupby(["scenario", "failure"])[["completed", "failed", "deadlocks", "throughput_per_hour", "mean_delivery_s", "mean_iterations"]].mean().round(2).to_string())
    g = fail.groupby(["scenario", "failure"])["throughput_per_hour"].mean().unstack()
    g.plot(kind="bar", figsize=(5, 3.4), color=["tab:gray", "tab:purple"], rot=0)
    plt.ylabel("orders per hour")
    plt.title("Robot stopped in an aisle")
    plt.legend(["no failure", "failure"])
    plt.tight_layout()
    plt.savefig(RESULTS / "failure.png", dpi=200)
    plt.close()
    print(f"Done in {time.time() - start:.0f} s. Files in {RESULTS}")


if __name__ == "__main__":
    main()