from collections import Counter
from dataclasses import dataclass, replace

from ..agents.action import Action


@dataclass
class Player:
    id: str
    position: str
    slot: int
    order: dict
    utility_function: object
    state: dict
    battery_per_segment: float


def _wait_vectors(length, total):
    """All ways to wait before each of 'length' segments, with at most 'total' waiting slots in all."""
    if length == 0:
        yield ()
    elif length == 1:
        for w in range(total + 1):
            yield (w,)
    else:
        for w in range(total + 1):
            for rest in _wait_vectors(length - 1, total - w):
                yield (w,) + rest


class Game:
    """Congestion game of docs/modeling.md (section 5).
    Players: the robots that have an order. Strategy: a route and the time slots used on it.
    Without coordination, n_e robots on the same (segment, slot) each suffer a delay tau * (n_e - 1).
    A profile (dict robot_id -> Action) with every n_e <= 1 respects the coupling constraint."""

    def __init__(self, kb, agents, strategy=None, tau=1.0, max_wait=4, blocked=None, build=True):
        self.kb = kb
        self.agents = agents
        self.strategy = strategy
        self.tau = tau
        self.max_wait = max_wait  # maximum number of waiting slots in a strategy
        # segments blocked after a failure (by default, what the robots know)
        self.blocked = set(blocked) if blocked is not None else set().union(*(getattr(a, "blocked", set()) for a in agents))
        self.players = {}
        self.unserved = []        # robots with no route
        self._strategies = {}
        for a in agents:
            if a.order is None:
                continue
            player = Player(a.id, a.state["position"], a.state["slot"], a.order, a.utility_function,
                            {"battery": a.state["battery"]}, getattr(a, "BATTERY_PER_SEGMENT", 2.0))
            if not build:  # only to evaluate profiles (metrics), no strategy set needed
                self.players[a.id] = player
                continue       
            actions = self._build_strategies(player)
            if actions:
                self.players[a.id] = player
                self._strategies[a.id] = actions
            else:
                self.unserved.append(a.id)
        self.ids = sorted(self.players)

    # ---- strategies ----
    @staticmethod
    def _route(layout, waypoints, banned):
        route = []
        for src, dst in zip(waypoints, waypoints[1:]):
            leg = layout.shortest_path(src, dst, forbidden=banned)
            if leg is None:
                return None
            route += leg
        return route

    def _build_strategies(self, p):
        """Same routes as the AGVAgent (shortest, plus one avoiding each segment), with every waiting pattern."""
        layout = self.kb.get_layout()
        banned = set(self.kb.safety_zones) | self.blocked
        waypoints = [p.position, p.order["origin"], p.order["destination"]]
        base = self._route(layout, waypoints, banned)
        if base is None:
            return []
        routes = [base]
        for segment in dict.fromkeys(base):
            alt = self._route(layout, waypoints, banned | {segment})
            if alt is not None and alt not in routes:
                routes.append(alt)
        actions = []
        for route in routes:
            for waits in _wait_vectors(len(route), self.max_wait):
                t, reservations = p.slot, []
                for segment, w in zip(route, waits):
                    t += 1 + w
                    reservations.append((segment, t))
                actions.append(Action("move", tuple(reservations), delivery_time=len(route),
                                      wait_time=float(sum(waits)),
                                      battery_cost=len(route) * p.battery_per_segment, target=p.order["id"]))
        return actions

    def strategies(self, pid):
        return self._strategies[pid]

    # ---- utilities ----
    @staticmethod
    def loads(profile):
        """n_e: number of robots on each (segment, slot)."""
        counts = Counter()
        for action in profile.values():
            counts.update(action.reservations)
        return counts

    def utility(self, pid, action, others):
        """U of robot pid for 'action', when 'others' (Counter) are the loads of the other robots."""
        p = self.players[pid]
        delay = self.tau * sum(others[e] for e in action.reservations)
        return p.utility_function.compute(p.state, replace(action, wait_time=action.wait_time + delay))

    def utilities(self, profile):
        counts = self.loads(profile)
        return {pid: self.utility(pid, a, counts - Counter(a.reservations)) for pid, a in profile.items()}

    def best_response(self, pid, others, current=None):
        """Best strategy of pid against 'others'. The current one is kept unless a strictly better one exists."""
        best_action, best_u = current, (self.utility(pid, current, others) if current else float("-inf"))
        for action in self._strategies[pid]:
            u = self.utility(pid, action, others)
            if u > best_u + 1e-9:
                best_action, best_u = action, u
        return best_action, best_u

    # ---- metrics ----
    def social_welfare(self, profile):
        return sum(self.utilities(profile).values())

    def potential(self, profile):
        """Rosenthal potential of modeling.md 5.1 (exact if beta is the same for all robots)."""
        counts = self.loads(profile)
        phi = 0.0
        for pid, a in profile.items():
            p = self.players[pid]
            uf = p.utility_function
            shortfall = max(0.0, uf.b_min - uf.battery_after(p.state, a))
            phi += 100.0 - uf.alpha * a.delivery_time - uf.beta * a.wait_time - uf.gamma * shortfall
        beta = next(iter(self.players.values())).utility_function.beta
        return phi - beta * self.tau * sum(n * (n - 1) / 2 for n in counts.values())

    def jain_index(self, profile):
        x = list(self.utilities(profile).values())
        return sum(x) ** 2 / (len(x) * sum(v * v for v in x)) if x else 1.0

    def price_of_anarchy(self, nash_profile, optimum_profile):
        """PoA = W(optimum) / W(Nash) (>= 1 when the optimum is exact). nan if there is no feasible optimum."""
        if not optimum_profile:
            return float("nan")
        return self.social_welfare(optimum_profile) / self.social_welfare(nash_profile)

    def evaluate(self, profile):
        counts = self.loads(profile)
        utilities = self.utilities(profile)
        n = len(profile)
        waits = sum(a.wait_time + self.tau * sum(counts[e] - 1 for e in a.reservations) for a in profile.values())
        return {
            "welfare": round(sum(utilities.values()), 3),
            "mean_utility": round(sum(utilities.values()) / n, 3) if n else 0.0,
            "jain": round(self.jain_index(profile), 4),
            "conflicts": sum(1 for c in counts.values() if c > 1),  # (segment, slot) used by several robots
            "total_wait": round(waits, 3),
            "mean_delivery_time": round(sum(a.delivery_time for a in profile.values()) / n + waits / n, 3) if n else 0.0,
            "utilities": {pid: round(u, 3) for pid, u in utilities.items()},
        }

    def run(self, strategy=None):
        """Applies a coordination strategy and measures the result."""
        strategy = strategy or self.strategy
        result = strategy.coordinate(self.agents, self)
        return {"strategy": strategy.name, **result, **self.evaluate(result["profile"])}