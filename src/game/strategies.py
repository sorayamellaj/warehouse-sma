from collections import Counter

from .strategy import CoordinationStrategy


class SelfishNavigation(CoordinationStrategy):
    """Scenario 1: each robot takes its own best route and ignores the others (no reservation)."""

    name = "selfish"

    def coordinate(self, agents, game):
        none = Counter()
        return {"profile": {pid: game.best_response(pid, none)[0] for pid in game.ids}, "iterations": 0}


class NashEquilibrium(CoordinationStrategy):
    """Scenario 2: best response dynamics under congestion costs, starting from the selfish profile.
    It converges to a pure Nash equilibrium because the game has an exact potential."""

    name = "nash"

    def __init__(self, max_rounds=100):
        self.max_rounds = max_rounds

    def coordinate(self, agents, game):
        profile = SelfishNavigation().coordinate(agents, game)["profile"]
        moves = 0
        for rounds in range(1, self.max_rounds + 1):
            changed = False
            for pid in game.ids:
                others = game.loads(profile) - Counter(profile[pid].reservations)
                action, _ = game.best_response(pid, others, profile[pid])
                if action != profile[pid]:
                    profile[pid] = action
                    moves += 1
                    changed = True
            if not changed:
                return {"profile": profile, "iterations": rounds, "moves": moves, "converged": True}
        return {"profile": profile, "iterations": self.max_rounds, "moves": moves, "converged": False}


class CentralizedOptimum(CoordinationStrategy):
    """Scenario 4: the reference. Maximizes the sum of utilities over the profiles that respect the coupling
    constraint (at most one robot per segment and slot).
    1. a greedy profile, improved by local search, gives a first solution;
    2. a branch and bound then looks for a better one (stops after max_nodes nodes).
    The result is exact (exact=True) when the search finishes, inside the strategy space of the Game
    (routes and waiting patterns of at most max_wait slots). Otherwise it is the best profile found."""

    name = "optimum"

    def __init__(self, max_nodes=300_000):
        self.max_nodes = max_nodes

    def coordinate(self, agents, game):
        ids = game.ids
        none = Counter()
        options = {pid: sorted(((game.utility(pid, a, none), a) for a in game.strategies(pid)),
                               key=lambda x: -x[0]) for pid in ids}
        profile = None
        for order in (ids, ids[::-1], sorted(ids, key=lambda pid: len(options[pid]))):  # a few orders, in case one fails
            profile = self._greedy(order, options)
            if profile is not None:
                break
        if ids and profile is None:
            return {"profile": {}, "exact": False, "nodes": 0, "feasible": False}
        profile = self._local_search(ids, options, profile or {})
        value = sum(u for pid in ids for u, a in options[pid] if a == profile[pid])

        bound = [0.0] * (len(ids) + 1)  # bound[i] = best possible utility of robots i.. (ignoring conflicts)
        for i in range(len(ids) - 1, -1, -1):
            bound[i] = bound[i + 1] + options[ids[i]][0][0]
        best = {"value": value, "profile": dict(profile)}
        used, current, nodes = set(), {}, [0]

        def search(i, total):
            if nodes[0] > self.max_nodes:
                return
            if i == len(ids):
                if total > best["value"] + 1e-9:
                    best["value"], best["profile"] = total, dict(current)
                return
            for u, action in options[ids[i]]:
                if total + u + bound[i + 1] <= best["value"] + 1e-9:
                    break  # options are sorted: no later option can do better
                nodes[0] += 1
                if used.isdisjoint(action.reservations):
                    used.update(action.reservations)
                    current[ids[i]] = action
                    search(i + 1, total + u)
                    used.difference_update(action.reservations)
                    del current[ids[i]]

        search(0, 0.0)
        return {"profile": best["profile"], "exact": nodes[0] <= self.max_nodes, "nodes": nodes[0], "feasible": True}

    @staticmethod
    def _greedy(ids, options):
        """Each robot, in turn, takes its best strategy that does not collide with the previous ones."""
        used, profile = set(), {}
        for pid in ids:
            for u, action in options[pid]:
                if used.isdisjoint(action.reservations):
                    profile[pid] = action
                    used.update(action.reservations)
                    break
            else:
                return None
        return profile

    @staticmethod
    def _local_search(ids, options, profile):
        """Each robot re-chooses its best strategy given the others, until nobody can improve."""
        improved = True
        while improved:
            improved = False
            for pid in ids:
                used = set()
                for other in ids:
                    if other != pid:
                        used.update(profile[other].reservations)
                current_u = next(u for u, a in options[pid] if a == profile[pid])
                for u, action in options[pid]:
                    if u <= current_u + 1e-9:
                        break
                    if used.isdisjoint(action.reservations):
                        profile[pid] = action
                        improved = True
                        break
        return profile