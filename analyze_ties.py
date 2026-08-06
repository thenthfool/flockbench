import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np

base_dir = Path("runs/portfolio-baseline")
cand_dir = Path("runs/portfolio-candidate")

baseline_metrics = json.loads((base_dir / "metrics.json").read_text())
candidate_metrics = json.loads((cand_dir / "metrics.json").read_text())

wins = 0
ties = 0
losses = 0

for k, b in baseline_metrics.items():
    if k in candidate_metrics:
        c = candidate_metrics[k]
        if c["total_welfare"] > b["total_welfare"]:
            wins += 1
        elif c["total_welfare"] == b["total_welfare"]:
            ties += 1
        else:
            losses += 1

print(f"Wins: {wins}, Ties: {ties}, Losses: {losses}, Total: {len(baseline_metrics)}")
