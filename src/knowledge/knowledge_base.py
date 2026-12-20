import threading
from pathlib import Path

from owlready2 import get_ontology

from .build_ontology import OWL_PATH
from .graph import Graph


class KnowledgeBase:
    """Knowledge base of the warehouse, backed by the OWL ontology (Owlready2).
    Agents query it for the layout, order priorities, safety zones and utility parameters.

    The ontology is read once at start-up and cached in Python objects, because Owlready2
    stores it in SQLite, which does not support concurrent queries from several agent threads."""

    def __init__(self, owl_path=OWL_PATH):
        self._lock = threading.RLock()
        self.onto = get_ontology("file://" + Path(owl_path).resolve().as_posix()).load()
        with self._lock:
            self._layout = self._build_layout()
            self._safety_zones = frozenset(s.name for s in self.onto.Segment.instances() if s.is_restricted)
            self._multipliers = {p.name: p.alpha_multiplier for p in self.onto.PriorityLevel.instances()}
            params = self.onto.params
            self._params = {k: getattr(params, k) for k in ("alpha", "beta", "gamma", "b_min")}
        self._orders = {}  # order_id -> "normal" | "express"

    def _build_layout(self):
        graph = Graph()
        for node in sorted(self.onto.Node.instances(), key=lambda n: n.name):
            graph.add_node(node.name, node.is_a[0].name)
        for seg in sorted(self.onto.Segment.instances(), key=lambda s: s.name):
            graph.add_segment(seg.name, seg.from_node.name, seg.to_node.name)
        return graph

    def get_layout(self):
        return self._layout

    @property
    def safety_zones(self):
        """Segments shared with humans (forbidden for robots)."""
        return sorted(self._safety_zones)

    def is_restricted(self, segment_id):
        return segment_id in self._safety_zones

    def register_order(self, order_id, priority="normal"):
        """Called when an order is created: stores its priority in the ontology (and in the cache)."""
        if priority not in self._multipliers:
            raise ValueError(f"Unknown priority: {priority}")
        with self._lock:
            with self.onto:
                self.onto.Order(order_id).has_priority = self.onto[priority]
            self._orders[order_id] = priority

    def get_priority(self, order_id):
        try:
            return self._orders[order_id]
        except KeyError:
            raise KeyError(f"Unknown order: {order_id}") from None

    def get_params(self, order_id=None):
        """Utility parameters for an order: alpha depends on the priority, beta/gamma/b_min are global."""
        multiplier = 1.0 if order_id is None else self._multipliers[self.get_priority(order_id)]
        return {
            "alpha": self._params["alpha"] * multiplier,
            "beta": self._params["beta"],
            "gamma": self._params["gamma"],
            "b_min": self._params["b_min"],
        }