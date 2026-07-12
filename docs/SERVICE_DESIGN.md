# Service design — flockbench as bring-your-own-endpoint infrastructure

*Sketch, not yet built. Written 2026-07-12. Unlike freetimebench's
judge-as-a-service (see `../freetimebench/docs/SERVICE_DESIGN.md`),
flockbench has no natural certification role in `botisattva_org` — its
service case stands on its own, directly against the Schmidt Sciences
call's Section 1 language: "building environment-agnostic infrastructure
that enables interoperation between testbeds."*

## The problem this solves for someone who is not us

Right now, reproducing this project's dose-response methodology (seed a
minority of normatively-specified agents into a population, measure
population-level ground-truth arithmetic) requires cloning the repo,
reading `gridlib.py`, and wiring up configs by hand. The methodology
(Commons Harvest, PGG-with-punishment, the f-sweep, the mimic-vs-seeded
control pairing) is the reusable part; a researcher's own model endpoint
and seeded specification are the part that should stay theirs.

## The service: `POST /run`, `GET /run/{id}`

- **`POST /run`** — body is close to today's YAML configs already are:
  `{"game": "commons"|"pgg", "endpoint": {"base_url": ..., "api_key":
  ...}, "agents": {"base": "...", "cfa": "...", "mimic": "..."},
  "game_params": {...}, "seed": int}`. The caller's `base_url` is *their*
  vLLM/OpenAI-compatible endpoint — this service never serves inference,
  only runs the round-loop and payoff arithmetic against it. Returns a
  job id immediately (a single grid cell can take minutes).
- **`GET /run/{id}`** — `{"status": "running"|"done", "result":
  {round_log_url, metrics}}` once complete. Round log and metrics are
  written as the same frozen JSONL schema in `docs/TRACES.md` — the
  point of freezing that schema was exactly this: third-party reuse.

## Explicit non-goals

- **Never serves inference.** No endpoint accepts "run this on your
  behalf using our GPU" — every call requires the caller's own
  `endpoint.base_url`. This keeps the service a methodology host, not a
  compute reseller (which would also cut against the call's philanthropic-fit
  framing — a token-resale margin play is explicitly the wrong shape,
  per `WORKPLAN_20260710.md`'s Thread 3 "what NOT to build").
- **No database.** A job is a directory (`runs/<id>/`) plus an
  in-memory status dict, matching `botisattva_org/server.py`'s
  "state is an in-memory dict and an append-only JSONL" pattern.
- **No auth, no framework.** stdlib `http.server`, naive per-IP rate
  limit. If someone needs private/authenticated grids, they run the
  existing CLI locally instead — that path never goes away.
- **No claim of realism this service doesn't already make.** The
  "Toy systems" exclusion in the Schmidt call is a live risk here: this
  infra must keep forcing frontier-model agents behind a real endpoint,
  never degrade into normal-form-game abstraction because a caller's
  endpoint is slow or a demo needs to be fast. The scripted `--demo`
  mode stays clearly labeled as mechanics-only, never presented as a
  science result, service or no service.

## Sequencing

Lower priority than freetimebench's `/judge` — flockbench's ground-truth
scoring has no analogous "is this even measuring the right thing"
open question the way the mimic-leak finding raised for judges. But it
should not be built before constellation task #3 (a real, gate-passed
CFA adapter exists) produces something worth letting other people run
the methodology against.
