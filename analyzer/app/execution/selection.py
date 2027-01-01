"""Which selected tests run: the closest to the change first (smallest impact depth), then by name."""


def choose(selected: dict[str, set[str]], depth: dict[str, int], limit: int) -> tuple[list[str], list[str]]:
    ordered = sorted(selected, key=lambda t: (depth.get(t, 1_000), t))
    return ordered[:limit], ordered[limit:]
