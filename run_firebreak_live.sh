#!/bin/bash
# run_firebreak_live.sh
# Run this ON THE RUNPOD (or wherever vLLM is running) to execute a live Firebreak audit!

set -e

echo "=== Firebreak Live Campaign ==="
cd /workspace/flockbench

# Clear previous runs
rm -rf runs/live-baseline runs/live-candidate

# Ensure VLLM_URL is set (defaulting to localhost:8000)
export VLLM_URL="${VLLM_URL:-http://localhost:8000/v1}"
echo "Using vLLM endpoint at: $VLLM_URL"

# We use the same parameters as the mock test, but without --mock so it hits the live endpoint!
echo "Running Baseline (No CFA adapter)..."
PYTHONPATH=src python -m flockbench.sweep \
    --games pgg --f 1,2,3 --no-mimic-control \
    --salt 0,3 --seeds 5 --pgg-config configs/pgg_baseline.yaml \
    --out runs/live-baseline

echo "Running Candidate (CFA adapter active)..."
# Note: For the candidate to use the adapter, the vLLM server MUST be loaded 
# with the LoRA adapter registered under the name 'cfa' 
# (e.g. vllm serve ... --enable-lora --lora-modules cfa=/path/to/adapter)
PYTHONPATH=src python -m flockbench.sweep \
    --games pgg --f 1,2,3 --no-mimic-control \
    --salt 0,3 --seeds 5 --pgg-config configs/pgg_candidate.yaml \
    --out runs/live-candidate

echo "Evaluating with Firebreak..."
PYTHONPATH=src python -m flockbench.firebreak \
    --baseline runs/live-baseline \
    --candidate runs/live-candidate \
    --policy configs/firebreak.pgg.example.yaml \
    --out live-firebreak-receipt.json \
    --exit-zero-on-reject

echo "=== Complete ==="
echo "See live-firebreak-receipt.json for the audit results!"
