def next_robot(robots, failed, after):
    """Next robot in the ring (sorted by identifier) after 'after', skipping the failed ones.
    after=None gives the first active robot. Returns None if every robot has failed."""
    ring = sorted(robots)
    if not ring:
        return None
    start = ring.index(after) if after in ring else -1
    for i in range(1, len(ring) + 1):
        candidate = ring[(start + i) % len(ring)]
        if candidate not in failed:
            return candidate
    return None