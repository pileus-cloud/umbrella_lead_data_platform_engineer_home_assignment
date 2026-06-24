# Cloud Cost Platform — Take-Home Assignment

Welcome. This is a small but realistic slice of a multi-cloud **cost data
platform**: it ingests billing exports from two cloud providers, normalizes them
into a common model, and serves both per-cloud and cross-cloud analysis.

It is a **working solution**. Your job is not to build it from scratch — it is
to evolve it, the way you would on the job: add a couple of features and make one
process scale. Heavy AI assistance is expected and encouraged — we care about your
judgment, not your typing speed. It's fine not to finish everything (see
[Submitting](#submitting)).

---

## The domain

Cloud providers each publish a billing export with a different shape, schema, and
file format. AWS publishes a wide **CSV** (Cost & Usage Report style); GCP
publishes nested **NDJSON** (billing-export style). We land those files, parse
and normalize them, write a **per-cloud table** for each provider (for
provider-specific analysis), and then copy everything into a **unified table**
with a common schema (for cross-cloud analysis).

```
        data/raw/aws/dt=YYYY-MM-DD/billing.csv       data/raw/gcp/dt=YYYY-MM-DD/billing.ndjson
                       │                                            │
              extract (Polars)                             extract (Polars)
                       │                                            │
              normalize (Polars)                          normalize (Polars)
                       │                                            │
              load → aws_billing                          load → gcp_billing      ← per-cloud tables
                       │                                            │
                       └─────────────── unify (SQL) ───────────────┘
                                          │
                                   unified_billing                                  ← cross-cloud table
```

### Data model

| Table | Grain | Purpose |
|-------|-------|---------|
| `aws_billing` | one raw AWS line item | provider-native, normalized AWS columns |
| `gcp_billing` | one raw GCP line item | provider-native, normalized GCP columns |
| `unified_billing` | one line item, any provider | common cross-cloud schema (the marts layer) |

The per-cloud tables keep provider-specific columns (e.g. GCP `commitment_term_months`,
AWS `reservation_arn`). The unified table keeps only the common vocabulary:
`usage_date, provider, account_id, service, charge_category, unblended_cost, currency`.

---

## Task overview

Three tasks in increasing depth, each building on the last. Full details are in
[Your tasks](#your-tasks) further down — this is just the shape, so you have the
context before you start:

- **Task 0 — Warm-up: carry an extra field through the pipeline.** Bring AWS's
  `reservation_term_months` through schema → migration → normalize → load, with one
  data-quality catch.
- **Task A — Feature: cost amortization.** Spread each upfront commitment fee evenly
  across its term so daily cost is comparable across days and providers.
- **Task B — Optimization: the unified load.** Make the per-batch rebuild
  incremental and idempotent, and the unified table efficient to query.

---

## Tech stack

- **Python 3.10+**, **Polars** for parsing/transform (`polars-lts-cpu` so it runs on any CPU)
- **PostgreSQL 16** as the warehouse (via Docker)
- **SQLAlchemy Core** for table definitions, **Alembic** for migrations
- `psycopg` (with `COPY`) for bulk loading
- **pytest** for tests

---

## Prerequisites

You only need:

- **Docker** with **Docker Compose v2** (`docker compose version` should work) — runs Postgres
- **Python 3.10+** (`python3 --version`)
- **make** — preinstalled on macOS/Linux; on Windows use **WSL** (or run the
  commands inside each Makefile target by hand)

No cloud accounts or credentials are required — the data is synthetic and the
database is local.

---

## Getting started

```bash
make setup     # create a venv and install dependencies; copies .env.example -> .env
make up        # start Postgres in Docker (waits until healthy)
make migrate   # apply database migrations (alembic upgrade head)
make data      # generate the synthetic raw billing files (deterministic)
make run       # run the full ETL pipeline
make test      # run the test suite
```

Or in one go: `make setup && make up && make migrate && make data && make run && make test`.

**Verify your setup** — `make test` passes, `make run` completes without error,
and the tables are populated:

```bash
make psql   # then, at the prompt:
#   SELECT count(*) FROM unified_billing;   -- should be > 0
```

Useful extras:

```bash
make psql                                  # open a psql shell
make reset                                 # wipe the DB volume and start clean
make help                                  # list all targets
.venv/bin/python -m cloudcost.pipeline --date 2024-02-01 --date 2024-02-02  # run specific dates
```

> **Windows:** `make` isn't native — either use WSL, or run the commands inside
> each Makefile target directly. Everything else is cross-platform.

### Repo layout

```
cloudcost/
  config.py        settings (DB connection from env / .env)
  db.py            SQLAlchemy engine + raw psycopg connection
  schema.py        SQLAlchemy Core table definitions  ← source of truth
  mappings.py      cross-cloud service / charge-type mappings
  extract.py       read raw CSV / NDJSON with Polars
  normalize.py     per-provider raw -> per-cloud shape
  load.py          Polars -> Postgres via COPY (idempotent per usage_date)
  unify.py         per-cloud -> unified_billing
  pipeline.py      orchestration + CLI
migrations/        Alembic (env.py wired to schema.py; 0001 initial)
scripts/
  generate_data.py deterministic synthetic data generator
tests/             a few unit tests for the normalization layer (a starting point)
data/raw/          generated raw files (gitignored)
```

---

## Your tasks

Work through them in order — each builds on the last. Commit as you go. When you
change the schema, do it through a migration (`alembic revision --autogenerate -m "..."`
after editing `cloudcost/schema.py`, then `make migrate`).

**Validating that your changes don't regress the pipeline is your responsibility.**
We ship only a few unit tests for the normalization layer as a starting point —
there is intentionally no safety net checking that costs still reconcile across
the per-cloud and unified tables, that re-runs stay idempotent, etc. Decide what
"correct" means, check it however you see fit, and add tests where they earn their
keep.

Also **write a short `NOTES.md`** (a template is provided) capturing your
decisions, assumptions, and trade-offs. That write-up matters as much as the code.

### Task 0 — Warm-up: carry the AWS reservation term through the pipeline

*Estimated: ~15 min.*

GCP commitments already arrive with `commitment_term_months` parsed into
`gcp_billing`. The AWS feed carries the equivalent in the
`reservation/TermLengthMonths` column — but the pipeline currently drops it.

Wire a new `reservation_term_months` (integer) column through the **AWS** path:
schema → migration → normalize → load.

**The catch:** the feed is dirty. `reservation/TermLengthMonths` sometimes leaks
onto non-purchase lines (e.g. `DiscountedUsage`). A term is only meaningful on the
reservation **purchase** line, where `line_item_type = 'RIFee'`. Populate
`reservation_term_months` **only** for `RIFee` rows; it must be `NULL` for every
other line type. Don't invent a term for on-demand usage.

*We look for:* a clean migration, the rule placed in the right layer, and
reconciliation still intact.

### Task A — Feature: cost amortization

*Estimated: ~45–60 min.*

Reserved Instances (AWS) and Committed Use Discounts (GCP) are billed as a single
large **upfront fee** on the purchase day. That makes daily cost spiky and hard to
compare. Finance wants an **amortized** view that spreads each upfront commitment
fee evenly across the days of its term.

**The concept, on one commitment.** A 1-year Reserved Instance billed as a single
$8,760 upfront fee is the *same money* as $24.13/day for a year
(`$8,760 ÷ 363 days`):

| As billed (unblended) | Amortized |
|---|---|
| ![One commitment, unblended](docs/commitment_unblended.png) | ![One commitment, amortized](docs/commitment_amortized.png) |

**Across all spend**, that turns the spiky daily total (every commitment purchase
is a one-day tower) into a smooth series:

| Total daily cost — unblended | Total daily cost — amortized |
|---|---|
| ![Total unblended](docs/cost_unblended.png) | ![Total amortized](docs/cost_amortized.png) |

> Within this 90-day window the amortized total is *lower* than the unblended
> total: long commitments are only partly elapsed, so only the days inside the
> window are counted (the rest amortizes in later months).

Add an `amortized_cost` measure to the unified model such that:

- for ordinary usage, `amortized_cost == unblended_cost`;
- for an upfront commitment purchase (AWS `RIFee` / GCP `commitment`), the upfront
  fee is spread **evenly across the calendar days of its term** (daily amount =
  `upfront / term_days`), starting at the commitment start date — the purchase-day
  spike must **not** appear in `amortized_cost`;
- **no money is created, lost, or double-counted:** the daily rate is exactly
  `upfront / term_days`, so over the full term it sums back to the upfront fee.
  (Materialize the schedule for term-days **within the loaded data window** — you
  don't pre-materialize the future.)
- it works for **both** providers (this is why Task 0 matters: AWS needs its term).

*We look for:* correctness of the spread (constant daily rate, spike removed),
where the amortization logic lives, handling of both providers, and idempotency
preserved.

### Task B — Optimization: incremental, idempotent unified load

*Estimated: ~45–60 min.*

`unify.rebuild_unified()` currently `TRUNCATE`s `unified_billing` and rebuilds it
from **all** per-cloud history on **every** run — even when only one day changed.
That doesn't scale, and the unified table isn't structured for the queries it
serves.

Optimize **the unified copy step** (this is the focus — you don't need to rework
the whole pipeline):

- make the rebuild **incremental** — process only the dates in the current batch,
  not the entire history;
- keep it **idempotent** — re-running a date is safe, and the incremental result
  must be **identical to a full rebuild**;
- make `unified_billing` **efficient to query** by usage date and provider
  (think partitioning and indexing) and justify your choices;
- **show the improvement** — include an `EXPLAIN (ANALYZE)` before/after, or a
  timing comparison, in your `NOTES.md`.

Constraints: don't regress correctness — costs must still reconcile and the
pipeline must stay idempotent (validating that is on you).

*We look for:* a correct incremental + idempotent design, sound partition/index
choices with justification, a demonstrated improvement, and no regression in
correctness.

---

## Submitting

Please submit:

- [ ] your code changes for the tasks you completed, committed with sensible messages
- [ ] migrations for any schema changes (under `migrations/versions/`)
- [ ] a filled-in **`NOTES.md`** (a template is provided) — decisions, trade-offs,
      assumptions, and what you'd do next with more time
- [ ] the test suite passing (`make test`), plus any tests you added

**How to send it:** push to a Git host (GitHub/GitLab — private is fine, add us as
a collaborator) **or** zip the repo *including the `.git/` folder* so we can see
your commit history. Please keep your history — incremental commits tell us how you
work.

We'll evaluate by reading your code and `NOTES.md`, then running:

```bash
make setup && make up && make migrate && make data && make run && make test
```

It's completely fine not to finish everything. Partial, correct, well-explained
work beats rushed-and-broken. Good luck!
