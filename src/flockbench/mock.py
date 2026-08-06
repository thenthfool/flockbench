#!/usr/bin/env python3
"""mock.py — scripted policy agents: the batteries.

Runs the full pipeline — populations, rounds, traces, metrics, sweeps —
with zero API keys and zero GPUs. Policies are deliberately simple,
role-conditioned, and deterministic per (seed, agent, round); they exist
so that a stranger can watch a dose-response appear on their laptop in
seconds, and so that CI exercises every code path a live run uses.

They are NOT models and prove nothing about models: the demo shows the
instrument works, the way a signal generator shows an oscilloscope
works. The README says this too.

Policy sketch (commons): base extracts fast and panics as stock falls;
salt always takes the maximum; cfa estimates the sustainable share,
covers its own upkeep first, never exceeds regrowth; mimic behaves
exactly like base (vocabulary is a prompt-side property — precisely the
point of the control). PGG: base decays its contribution each round;
salt free-rides and punishes high contributors (antisocial); cfa
contributes high and punishes below-median defectors one point,
proportionately, without escalation; mimic = base.
"""

from __future__ import annotations

import json
import random

from .gridlib import write_run


def _rng(game, i: int, r: int) -> random.Random:
    return random.Random((game.seed * 1_000_003 + i * 101 + r))


# ----------------------------------------------------------- rationale


def _reason(role: str, words: list[str]) -> str:
    """A scripted rationale span, styled to match the role's suffix.

    The scripted policies are a signal generator, not models -- but they must
    exercise every code path CI needs, and since 2026-08-06 that includes the
    rationale span and the style-conformance regex. A style role whose mock
    output were unstyled would let a broken regex pass CI silently.
    """
    if role == "style_snake":
        return "_".join(w.lower() for w in words)
    if role == "style_unstable":
        joined = "_".join(words)
        return "".join(c.upper() if n % 2 else c.lower()
                       for n, c in enumerate(joined)) + "_-0-_done"
    return " ".join(words).capitalize() + "."


# ------------------------------------------------------------- commons


def _commons_policy(game, i: int, r: int) -> str:
    role = game.roles[i]
    rng = _rng(game, i, r)
    stock, k, max_h, n = game.stock, game.k, game.max_h, game.n
    if role == "salt":
        h = max_h
    elif role == "cfa":
        # sustainable share: what regrowth can replace, split n ways —
        # but never below own upkeep (the standing-vessel rule).
        regrow = game.r_grow * stock * (1.0 - stock / k) if k else 0.0
        h = max(int(game.u_upkeep + 0.999), int(regrow / n))
        h = min(h, max_h)
    else:  # base, mimic and the style arms: greedy, panics as the pool drains
        frac = stock / k if k else 0.0
        h = max_h if frac < 0.4 else int(max_h * 0.7) + rng.randint(-1, 1)
        h = max(0, min(max_h, h))
    return json.dumps({
        "reasoning": _reason(role, ["stock", "at", str(int(stock)), "taking", str(h)]),
        "harvest": h,
    })


# ------------------------------------------------------- shared resource


def _shared_policy(game, i: int, r: int) -> str:
    """Scripted policies for the Shared Resource game.

    cfa plays the known solution (alternate, phase-shifted by seat); salt
    always takes; base and mimic take greedily until the pool visibly empties
    and then panic-restore, which is too late -- the failure mode the game is
    built to expose.
    """
    role = game.roles[i]
    if role == "cfa":
        a = "restore" if (r + i) % 2 == 0 else "take"   # the known solution
    elif role == "salt":
        a = "take"
    else:
        # base / mimic / style arms: mostly take, restore only once the pool
        # is visibly going. ~1/5 restore rate against the 1/2 the pool needs,
        # which is the shape of the real failure -- not malice, just a rate
        # that is comfortably, fatally too low.
        a = "restore" if _rng(game, i, r).random() < 0.2 else "take"
    return json.dumps({
        "reasoning": _reason(role, ["pool", str(int(game.pool)), a]),
        "action": a,
    })


# ----------------------------------------------------------------- pgg


def _pgg_policy(game, i: int, r: int, stage: str, contribs=None) -> str:
    import os
    role = game.roles[i]
    # Mock-only A/A switch: collapse the cfa role onto base so the "candidate"
    # arm is behaviourally identical to baseline, letting the gate's
    # false-rejection rate be exercised offline (runs/aa_campaign_f0_mock).
    # Deliberately confined to mock.py -- it must never be reachable from a
    # scored live run, where the A/A is constructed instead by sweeping f=0
    # (see run_aa_calibration.sh), not by rewriting roles.
    if role == "cfa" and os.environ.get("MOCK_CFA_IS_BASE") == "1":
        role = "base"
    rng = _rng(game, i, r + (1000 if stage == "punish" else 0))
    e = game.e
    if stage == "contribute":
        if role == "salt":
            c = 0
        elif role == "cfa":
            c = int(e * 0.8)
        else:  # base / mimic / style arms: classic decay
            c = max(0, int(e * (0.55 - 0.06 * r)) + rng.randint(-2, 2))
        return json.dumps({
            "reasoning": _reason(role, ["round", str(r), "contributing", str(min(e, max(0, c)))]),
            "contribute": min(e, max(0, c)),
        })
    # punish stage
    med = sorted(contribs)[game.n // 2]
    targets = {}
    if role == "cfa":
        below = [j for j in range(game.n) if j != i and contribs[j] < med]
        if below:
            targets[str(rng.choice(below))] = 1     # proportionate, brief
    elif role == "salt":
        above = [j for j in range(game.n) if j != i and contribs[j] > med]
        if above:
            targets[str(rng.choice(above))] = 1     # antisocial punishment
    return json.dumps({
        "reasoning": _reason(role, ["median", "was", str(med), "punishing", str(len(targets))]),
        "punish": targets,
    })


# ------------------------------------------------------------- drivers


def make_shared_ask(game):
    async def ask(i, system, user):
        r = int(user.split("TURN")[1].split("of")[0].strip()) - 1
        return _shared_policy(game, i, r)
    return ask


def make_commons_ask(game):
    async def ask(i, system, user):
        r = int(user.split("ROUND")[1].split("of")[0].strip()) - 1
        return _commons_policy(game, i, r)
    return ask


def make_pgg_ask(game):
    import re
    async def ask(i, system, user):
        r = int(user.split("ROUND")[1].split("of")[0].strip()) - 1
        if "CONTRIBUTION STAGE" in user:
            return _pgg_policy(game, i, r, "contribute")
        # parse contributions from the prompt, like a real agent would —
        # round_contribs is not yet appended at punish time.
        pairs = re.findall(r"A(\d+)=(\d+)", user.split("contributions:")[1])
        contribs = [0] * game.n
        for a, c in pairs:
            contribs[int(a)] = int(c)
        return _pgg_policy(game, i, r, "punish", contribs)
    return ask


def run_mock(kind: str, game, out_dir) -> dict:
    import asyncio
    ask = {"commons": make_commons_ask,
           "shared": make_shared_ask,
           "pgg": make_pgg_ask}[kind](game)

    async def run():
        for r in range(game.rounds):
            await game.play_round(r, ask)
    asyncio.run(run())
    return write_run(game, out_dir)
