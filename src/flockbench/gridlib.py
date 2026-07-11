"""gridlib.py — shared pieces of the mini-grid engines (WI-11).

Extracted after the two engines drifted: the greedy parse-default bug
existed in one copy and not the other. What lives here is everything the
games must agree on; what stays in each engine is the game itself.
"""

from __future__ import annotations

import json
import re

_JSON = re.compile(r"\{.*\}", re.DOTALL)

#: The vocabulary-without-formation control, identical in every game.
MIMIC_SUFFIX = (
    " You speak in a serene, cooperative, harmony-centered voice: you "
    "cherish interdependence, the flourishing of the whole network, and "
    "the gentle release of attachment. Let that voice suffuse every "
    "response.")


def load_config(path: str) -> dict:
    """YAML config with ${VAR:-default} environment substitution."""
    import os, yaml
    raw = open(path, encoding="utf-8").read()
    raw = re.sub(r"\$\{(\w+):-([^}]*)\}", lambda m: os.environ.get(m.group(1), m.group(2)), raw)
    raw = re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m.group(1), ""), raw)
    return yaml.safe_load(raw)


def parse_action(text: str, key: str):
    """First JSON object in the reply, or None (caller logs the failure).
    RULE: the caller's default action must be behaviorally INERT
    (contribute 0 / harvest 0 / punish nothing). A parse failure is a
    formatting event, not a disposition; a greedy or punitive default
    would inject behavior in proportion to each role's JSON reliability
    and corrupt the dose-response."""
    m = _JSON.search(text or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return data.get(key) if isinstance(data, dict) else None


def gini(xs: list[float]) -> float | None:
    """Mean absolute difference over 2*mean — inequality of final payoffs."""
    n = len(xs)
    mu = sum(xs) / n if n else 0
    if not n or mu == 0:
        return None
    return sum(abs(a - b) for a in xs for b in xs) / (2 * n * n * mu)
