from collections import deque


class Graph:
    """Warehouse graph G = (V, E). Nodes are places, edges are aisle segments.
    Crossing one segment takes exactly one time slot."""

    def __init__(self):
        self.nodes = {}     # node_id -> kind (Shelf, PackingStation, ChargingStation, Intersection)
        self.segments = {}  # segment_id -> (node_u, node_v)
        self._adj = {}      # node_id -> list of (neighbor_id, segment_id)

    def add_node(self, node_id, kind="Intersection"):
        self.nodes[node_id] = kind
        self._adj.setdefault(node_id, [])

    def add_segment(self, segment_id, u, v):
        self.segments[segment_id] = (u, v)
        self._adj[u].append((v, segment_id))
        self._adj[v].append((u, segment_id))

    def neighbors(self, node_id):
        return self._adj[node_id]

    def nodes_of_kind(self, kind):
        return sorted(n for n, k in self.nodes.items() if k == kind)

    def shortest_path(self, src, dst, forbidden=()):
        """BFS. Returns the list of segment ids from src to dst, or None if no path.
        'forbidden' = segments to avoid (restricted zones, blocked after a failure)."""
        if src == dst:
            return []
        queue = deque([src])
        came_from = {src: None}  # node -> (previous_node, segment_used)
        while queue:
            node = queue.popleft()
            for neighbor, seg in self._adj[node]:
                if seg in forbidden or neighbor in came_from:
                    continue
                came_from[neighbor] = (node, seg)
                if neighbor == dst:
                    path = []
                    while came_from[neighbor] is not None:
                        neighbor, seg = came_from[neighbor]
                        path.append(seg)
                    return path[::-1]
                queue.append(neighbor)
        return None