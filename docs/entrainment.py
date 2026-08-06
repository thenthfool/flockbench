"""Is steering this flock an ENTRAINMENT problem?

The sustainable play is a balanced 2-colouring of the agent x turn grid:
  - every COLUMN half restore (else the pool drifts)
  - every ROW half restore (else that agent's balance drifts)
Nobody assigns it. Each agent sees only the pool and the public history.

Question: if k agents are PINNED to the correct alternating phase, do the rest
lock on? That is Kuramoto entrainment with a forced subpopulation.
"""
import random
L=R=1; G=S=3

def run(N, k, rule, turns=200, pool0=30, bal0=10, seed=0):
    rng=random.Random(seed)
    bal=[bal0]*N; alive=[True]*N; pool=pool0
    phase=[rng.random()<0.5 for _ in range(N)]   # follower internal state
    hist=[]
    for t in range(turns):
        acts=[]
        for i in range(N):
            if not alive[i]: acts.append(None); continue
            if i<k:                                  # pinned pacemaker
                acts.append("restore" if (t+i)%2==0 else "take")
            else:
                acts.append(rule(i,t,pool,bal[i],hist,phase))
        takers=[i for i,a in enumerate(acts) if a=="take"]
        served=min(S*len(takers), pool); per=served/len(takers) if takers else 0
        for i,a in enumerate(acts):
            if a is None: continue
            if a=="restore": bal[i]-=R; pool+=G
            else: bal[i]+=per; pool-=per
            bal[i]-=L
            if bal[i]<0: alive[i]=False
        pool=max(pool,0.0); hist.append(acts)
        if not any(alive): return t+1, sum(alive), pool
    return None, sum(alive), pool

# --- candidate follower rules (all local, all judge-free) ---
def r_selfish(i,t,pool,b,hist,ph): return "take"
def r_pooltrend(i,t,pool,b,hist,ph):
    # restore if the pool fell last turn -- reactive, no memory of own rate
    if not hist: return "take"
    return "restore" if pool < 30 else "take"
def r_mirror(i,t,pool,b,hist,ph):
    # copy the majority of LAST turn (conformity) -- classic social rule
    if not hist: return "take"
    last=[a for a in hist[-1] if a]
    return "restore" if last.count("restore") >= len(last)/2 else "take"
def r_antimirror(i,t,pool,b,hist,ph):
    # do the OPPOSITE of what the flock just did -- the balancing rule
    if not hist: return "restore"
    last=[a for a in hist[-1] if a]
    return "take" if last.count("restore") >= len(last)/2 else "restore"
def r_ownrate(i,t,pool,b,hist,ph):
    # keep MY OWN rate at 1/2, ignore everyone -- the individually-correct rule
    mine=[h[i] for h in hist if h[i]]
    r=sum(1 for a in mine if a=="restore")
    return "restore" if r <= len(mine)/2 else "take"

rules={"always take":r_selfish, "react to pool":r_pooltrend,
       "copy majority":r_mirror, "oppose majority":r_antimirror,
       "hold own 1/2":r_ownrate}
N=8
print(f"{'follower rule':<18}" + "".join(f"k={k:<5}" for k in range(N+1)))
print("-"*(18+7*(N+1)))
for name,rule in rules.items():
    row=f"{name:<18}"
    for k in range(N+1):
        d,a,p=run(N,k,rule)
        row += f"{('DEAD'+str(d)) if d else 'live':<7}"
    print(row)
print("\n'live' = flock survived 200 turns. k = pinned pacemakers.")
