# Contributing

## Local setup

```bash
docker compose up -d --build
```

Services (see `docker-compose.yml`): `management-app` (FastAPI + Telethon,
:8030), `channel-audience-app` and `detection-app` (analytics, :8010/:8020),
`client-app` (React/nginx, :5002), `postgres`.

Never commit `sessions/` (live Telegram login) or anything under `output*/`
or `testkit/results/` - see `.gitignore` and `SECURITY.md`.

## Tests

```bash
pip install -r TelegramParser.ServerPy/requirements.txt pytest
pytest tests/
```

Most files under `tests/` are currently skipped stubs tied to a specific
checklist requirement ID (see each file's docstring and
`docs/requirements_traceability.csv`) - replace the `pytest.mark.skip` with
a real test as each capability is implemented.

## External contributions / CLA

Per the project checklist (§6), contributions from outside the core team
will require a signed Contributor License Agreement. The CLA document
itself is not drafted yet (TODO - needs legal review); until it exists,
please open an issue to discuss before sending a pull request.

## Style

- Python: no enforced formatter/linter configured yet - match the existing
  style in the file you're editing.
- JS/React (`telegramparser.client/`): `npm run lint` (ESLint config already
  in the project).
