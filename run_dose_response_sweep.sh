#!/bin/bash

# Dose-Response Sweep for N=20 Populations
# Tests Altruistic Fraction from 0% to 30% (f=0 to 6)

python -m flockbench.sweep \
  --games pgg,commons \
  --f 0,1,2,3,4,5,6 \
  --salt 0,2 \
  --seeds 5 \
  --pgg-config configs/pgg_n20.yaml \
  --commons-config configs/commons_n20.yaml \
  --out runs/campaign_dose_response
