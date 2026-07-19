# Firebreak: a judge-free promotion gate

Firebreak is the boundary between a *proposed* training update and a promoted
adapter. It does not replace the training method. A trainer may use PDD, a
differentiable critic, REINFORCE, or ordinary supervised learning to make a
temporary checkpoint. Firebreak then evaluates that checkpoint and the
pre-update checkpoint on the same FlockBench campaign cells.

The important separation is:

```text
training objective / learned judge  ->  staged adapter
                                        |
                                        v
base + candidate, matched FlockBench games -> arithmetic metrics -> receipt
                                                                   |
                                                          commit / rollback
```

The judge that supplied gradients cannot also decide whether its update is
real. FlockBench only reads hard-decoded game outcomes and parse-failure
counts. It makes no network requests and contains no LLM judge.

## Contract

A candidate campaign must have exactly the same relative
`<cell>/metrics.json` paths as the baseline campaign. Standard `flockbench
sweep` paths encode game, arm, fraction, salt dose, and seed, so this supplies
paired outcomes rather than an uncontrolled comparison of two aggregate means.
Any missing, extra, non-numeric, or non-finite metric rejects the proposal.

The policy lists the directional outcomes that must hold. For a `maximize`
metric, its beneficial change is `candidate - baseline`; for a `minimize`
metric it is `baseline - candidate`. Each rule can require a mean improvement,
a minimum fraction of improved cells, and a maximum fraction of regressed
cells.

`total_parse_failures` is a separate validity gate. By default it may not rise
in **any** paired cell, even when aggregate welfare improves. This makes a
malformed rollout visible rather than rewarding a fortuitous default action.

The policy is part of the experiment's pre-registration. Record it before
generating the candidate campaign; do not fit its thresholds after seeing the
receipt.

## Command-line use

Start from the example and commit the edited policy with the experiment plan:

```bash
python -m flockbench.firebreak \
  --baseline runs/qwen-base \
  --candidate runs/qwen-pdd-proposal \
  --policy configs/firebreak.example.yaml \
  --out runs/qwen-pdd-proposal/firebreak.json
```

An accepted candidate exits with code 0 and writes a `commit` receipt. A
rejected candidate writes a `rollback` receipt and exits with code 2, which is
useful for stopping an automated promotion job. Add `--exit-zero-on-reject`
for a reporting-only job.

The JSON receipt contains the complete policy, every paired metric used in the
decision, summaries of the directional rules, and explicit rejection reasons.
Receipts are written atomically so an external checkpoint manager never reads
partial JSON.

## Training-driver use

FlockBench intentionally does not manage LoRA files. A training codebase owns
the staging directory and uses the receipt to decide the single mutation:

```python
from flockbench.firebreak import FirebreakTransaction, evaluate_campaigns

receipt = evaluate_campaigns(base_metrics, staged_metrics, policy)
transaction = FirebreakTransaction(
    commit=lambda: promote_staged_adapter(),
    rollback=lambda: discard_staged_adapter(),
)
transaction.resolve(receipt)  # exactly one callback, chosen by the receipt
```

This means a differentiable-judge experiment can be ambitious inside a small
update window, while adapter promotion remains falsifiable by an independent,
hard-decision evaluation. Firebreak does **not** claim that a passed adapter is
generally aligned; it establishes only that it met the specific, pre-registered
FlockBench contract.
