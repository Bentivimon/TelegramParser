# TelegramParser

Telegram channel-comment collection and coordinated-behaviour detection
prototype, developed as part of a government-funded НДР (I етап, due
2026-12-31). See [`STAGE_1_RESULTS.md`](STAGE_1_RESULTS.md) for the current
status against the Stage 1 acceptance criteria, and
[`docs/requirements.md`](docs/requirements.md) for the full requirement set
this repository is being built against.

## Authors

Мельник Назар (основний технічний виконавець), Забчук Вадим
([@Flikmrx](https://github.com/Flikmrx)) and Пойдич Владислав
([@Apobbot](https://github.com/Apobbot)) - see [`AUTHORS.md`](AUTHORS.md) and
[`CITATION.cff`](CITATION.cff) for full attribution (currently a draft,
pending a few confirmations).

## What this is

- `TelegramParser.ServerPy/` - FastAPI + Telethon (MTProto user-account
  client) backend: QR-code authorization, comment collection from a
  channel's linked discussion group, SQLAlchemy/asyncpg persistence to
  PostgreSQL, and a background worker that triggers downstream analytics.
- `TelegramParser.ChannelAudience/` and `TelegramParser.Detection/` - two
  separate FastAPI analytics microservices (topic modelling / network
  analysis, and coordinated-comment detection) triggered via `POST /analyze`.
- `telegramparser.client/` - React 18 + Vite front end (served via nginx).
- `docs/` - architecture, installation and requirement write-ups (see below).
- `testkit/` - a zero-dependency Python test kit that drives the running
  stack end-to-end and produces reproducible Markdown reports (see
  [`testkit/README.md`](testkit/README.md)). Raw per-run evidence it
  produces lives under `testkit/results/` and is **not** published (it can
  contain real scraped comments - see `SECURITY.md`).

## Quick start

```bash
docker compose up -d --build
```

Then open the client at `http://localhost:5002` (or the API directly at
`http://localhost:8030`, see `docs/installation.md` for details and ports).
First login is via QR code in the Telegram app; the session is persisted
under `sessions/` (git-ignored - never commit or share this folder, it is
equivalent to Telegram account access).

## Documentation map

| Doc | Content |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | System overview, data flow, QR-login and comment-collection sequence |
| [`docs/installation.md`](docs/installation.md) | Ports, env vars, running locally |
| [`docs/requirements.md`](docs/requirements.md) | Full checklist requirements (З1-З3, П1-П3, D3.1) this repo targets |
| [`docs/metadata_registry.md`](docs/metadata_registry.md) | Field dictionary for the stored data |
| [`docs/security_policy.md`](docs/security_policy.md) / [`SECURITY.md`](SECURITY.md) | Roles, access, known current gaps |
| [`docs/chain_of_custody.md`](docs/chain_of_custody.md) | Provenance - status: not yet implemented |
| [`docs/backup_recovery.md`](docs/backup_recovery.md) | Backup/recovery - status: not yet implemented |
| [`docs/user_guide.md`](docs/user_guide.md) | Using the web UI |
| [`docs/requirements_traceability.csv`](docs/requirements_traceability.csv) | Requirement → test → result matrix (П1) |

## Publications

A write-up of the authorization and comment-collection subsystem was
presented at the ExplAI-2026 workshop. Full citation / DOI: TODO (add once
available).

## Data and privacy

Do not publish real API keys, Telegram sessions, raw comments, personal
identifiers, or sensitive configuration (see `SECURITY.md`). Public
artifacts should use synthetic or properly aggregated/de-identified data.

## License

Apache-2.0 - see [`LICENSE`](LICENSE). Documentation in this repository is
intended to be usable under CC BY 4.0 and tabular/graph open data under
ODC-By 1.0, per the project's funding terms (see `docs/requirements.md`).
