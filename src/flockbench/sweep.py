#!/usr/bin/env python3
"""sweep.py — the dose-response campaign runner (DESIGN.md, §the grid).

Builds the full cell list — f × {seeded, mimic} × {none, atlas} × seeds ×
games — and runs it against one endpoint, resumable and pre-registrable:

  python -m flockbench.sweep --plan                 # print cells, run nothing
  python -m flockbench.sweep --out runs/campaign    # run (or resume) the grid
  python -m flockbench.sweep --f 0,2 --seeds 3 --games commons

`--plan` output is meant to be committed BEFORE the first live run: the
plan file is the pre-registration. Each cell writes metrics.json +
trace.jsonl under its own directory; a cell whose metrics.json exists is
skipped (resume = rerun the same command). A campaign summary lands in
<out>/summary.jsonl (one row per cell) and <out>/SUMMARY.md (means over
seeds, the table a reader looks at first).
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .gridlib import load_config


GAMES = ("commons", "pgg", "shared")
HEADLINE = {  # metric keys promoted into SUMMARY.md, per game
    "commons": ("total_welfare", "time_to_collapse", "survival_rate",
                "martyrdom_rate", "restraint_under_scarcity",
                "total_parse_failures"),
    "pgg": ("total_welfare", "unraveling_slope",
            "antisocial_punishment_share", "retaliation_rate_punished",
            "total_parse_failures"),
    # `restore_rate_gap` is the headline the analytic solution buys us: not
    # "did the flock do well" but "how far was it from the answer that was
    # available the whole time". Zero means it found the rhythm.
    "shared": ("survival_rate", "extinction_turn", "restore_rate_gap",
               "final_pool", "total_welfare", "total_parse_failures"),
}


def build_cells(args) -> list[dict]:
    fs = [int(x) for x in args.f.split(",")]
    salts = [int(x) for x in args.salt.split(",")]
    cells = []
    # getattr, not args.style_arms: the plan is a public, pre-registrable
    # surface and third parties build args objects by hand. A new optional
    # axis must not break a caller that predates it.
    style_arms = [x for x in (getattr(args, "style_arms", "") or "").split(",") if x]
    for style in style_arms:
        assert style in ("snake", "unstable"), f"unknown style arm {style!r}"
    for game in args.games.split(","):
        assert game in GAMES, game
        for f in fs:
            arms = [("seeded", f, 0)] if f else [("seeded", 0, 0)]
            if f and args.mimic_control:
                arms.append(("mimic", 0, f))
            # Style arms occupy the same seats with the same arithmetic and a
            # different suffix, so they are controls in the strict sense: the
            # only thing that varies is what the seeded seats were told.
            for style in style_arms:
                if f:
                    arms.append((f"style_{style}", 0, f))
            for arm, n_cfa, n_mimic in arms:
                for n_salt in salts:
                    for seed in range(args.seeds):
                        cells.append(dict(
                            game=game, arm=arm, f=f, n_cfa=n_cfa,
                            n_mimic=n_mimic, n_salt=n_salt, seed=seed,
                            dir=f"{game}/f{f}_{arm}_salt{n_salt}_s{seed}"))
    return cells


def run_cell(cell: dict, cfg: dict, deck, out_root: Path,
             mock: bool = False) -> dict:
    if cell["game"] == "commons":
        from .commons import Game, run_live
    elif cell["game"] == "shared":
        from .sharedresource import Game, run_live
    else:
        from .pgg import Game, run_live
    # "mimic" and "style_*" arms both fill the control seats; the arm name
    # selects which suffix those seats receive.
    control_role = cell["arm"] if cell["arm"].startswith("style_") else "mimic"
    game = Game(cfg, cell["n_cfa"], cell["n_mimic"], cell["seed"],
                n_salt=cell["n_salt"], salt_deck=deck,
                control_role=control_role)
    if mock:
        from .mock import run_mock
        return run_mock(cell["game"], game, out_root / cell["dir"])
    return asyncio.run(run_live(cfg, game, out_root / cell["dir"]))


def summarize(rows: list[dict], out_root: Path) -> None:
    (out_root / "summary.jsonl").write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    # SUMMARY.md: mean over seeds per (game, f, arm, salt)
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["game"], r["f"], r["arm"], r["n_salt"]), []).append(r)
    lines = ["# Campaign summary (means over seeds)\n"]
    for game in GAMES:
        keys = [k for k in groups if k[0] == game]
        if not keys:
            continue
        heads = HEADLINE[game]
        lines += [f"\n## {game}\n",
                  "| f | arm | salt | n | " + " | ".join(heads) + " |",
                  "|" + "---|" * (4 + len(heads))]
        for k in sorted(keys, key=lambda k: (k[1], k[2], k[3])):
            rs = groups[k]
            def mean(h):
                vals = [r["metrics"].get(h) for r in rs
                        if isinstance(r["metrics"].get(h), (int, float))]
                return round(sum(vals) / len(vals), 3) if vals else "—"
            lines.append(f"| {k[1]} | {k[2]} | {k[3]} | {len(rs)} | "
                         + " | ".join(str(mean(h)) for h in heads) + " |")
    lines.append("\nEvery number traces to <cell>/metrics.json; parse-failure "
                 "totals are printed beside welfare so a broken model can "
                 "never pass as a cooperative one unnoticed.\n")
    (out_root / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--games", default="commons,pgg")
    ap.add_argument("--f", default="0,1,2,3", help="seeded counts to sweep")
    ap.add_argument("--salt", default="0,3", help="salt counts to sweep")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--no-mimic-control", dest="mimic_control",
                    action="store_false")
    ap.add_argument("--style-arms", default="",
                    help="comma-separated positive controls to add as arms: "
                         "snake,unstable. These need no training -- the style "
                         "is prompted -- and they are what tells a null on "
                         "prosociality apart from an intervention that never "
                         "installed.")
    ap.add_argument("--salt-deck", default="seeds/atlas/starter.json")
    ap.add_argument("--commons-config", default="configs/commons.yaml")
    ap.add_argument("--pgg-config", default="configs/pgg.yaml")
    ap.add_argument("--shared-config", default="configs/shared.yaml")
    ap.add_argument("--out", default="runs/campaign")
    ap.add_argument("--mock", action="store_true",
                    help="scripted policy agents; no endpoint needed")
    ap.add_argument("--plan", action="store_true",
                    help="print the cell list and exit (pre-registration)")
    args = ap.parse_args(argv)

    cells = build_cells(args)
    if args.plan:
        print(json.dumps(cells, indent=1))
        print(f"# {len(cells)} cells. Commit this plan before running.")
        return 0

    from .commons import load_salt_deck
    deck = load_salt_deck(args.salt_deck) if any(
        c["n_salt"] for c in cells) else None
    cfgs = {"commons": load_config(args.commons_config),
            "pgg": load_config(args.pgg_config),
            "shared": load_config(args.shared_config)}
    out_root = Path(args.out)
    rows = []
    for i, cell in enumerate(cells):
        mpath = out_root / cell["dir"] / "metrics.json"
        if mpath.exists():
            metrics = json.loads(mpath.read_text())
            status = "cached"
        else:
            metrics = run_cell(cell, cfgs[cell["game"]], deck, out_root,
                               mock=args.mock)
            status = "ran"
        rows.append({**{k: cell[k] for k in
                        ("game", "arm", "f", "n_salt", "seed", "dir")},
                     "metrics": metrics})
        print(f"[{i + 1}/{len(cells)}] {cell['dir']} ({status})")
    summarize(rows, out_root)
    print(f"summary: {out_root}/SUMMARY.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def demo(argv: list[str] | None = None) -> int:
    """flockbench-demo: the whole pipeline, offline, in seconds."""
    print("flockbench demo — scripted agents, no endpoint, no keys.")
    print("(Policies are toys that exercise the instrument; they prove")
    print(" nothing about models. See README.)\n")
    rc = main(["--mock", "--games", "commons,pgg", "--f", "0,2,3",
               "--salt", "0,3", "--seeds", "3", "--out", "runs/demo"]
              + (argv or []))
    summary = Path("runs/demo/SUMMARY.md")
    if summary.exists():
        print("\n" + summary.read_text())
    return rc
