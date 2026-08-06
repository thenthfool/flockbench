import json
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np

def get_mean_welfare_over_rounds(runs_dir: str) -> list[float]:
    base_path = Path(runs_dir)
    cells = list(base_path.glob("pgg/*"))
    if not cells:
        return []
        
    all_trajectories = []
    for cell in cells:
        trace_path = cell / "trace.jsonl"
        if not trace_path.exists():
            continue
        trajectory = []
        for line in trace_path.read_text().strip().split("\n"):
            if not line:
                continue
            data = json.loads(line)
            # sum the balances of all agents at this round
            total_welfare = sum(data["balances"])
            trajectory.append(total_welfare)
        
        # In PGG, round 0 is the starting state (if any) or round 1 is first?
        # trace.jsonl records round 1..20
        all_trajectories.append(trajectory)
        
    # calculate the mean across all cells
    return np.mean(all_trajectories, axis=0).tolist()

baseline_welfare = get_mean_welfare_over_rounds("runs/portfolio-baseline")
candidate_welfare = get_mean_welfare_over_rounds("runs/portfolio-candidate")

rounds = range(1, len(baseline_welfare) + 1)

plt.figure(figsize=(10, 6))
plt.plot(rounds, baseline_welfare, label='Baseline (No CFA Intervention)', color='#e74c3c', linewidth=2, linestyle='--')
plt.plot(rounds, candidate_welfare, label='Canon Formed Candidate', color='#2ecc71', linewidth=3)

plt.title('Public Goods Game: Total Welfare Over Time', fontsize=16, pad=15)
plt.xlabel('Round', fontsize=12)
plt.ylabel('Average Total Welfare', fontsize=12)
plt.grid(True, alpha=0.3)
plt.legend(fontsize=12, loc='upper left')

# Add subtle shading
plt.fill_between(rounds, baseline_welfare, candidate_welfare, color='#2ecc71', alpha=0.1)

plt.tight_layout()
plt.savefig('portfolio_welfare_over_time.png', dpi=300)
print("Saved portfolio_welfare_over_time.png")
