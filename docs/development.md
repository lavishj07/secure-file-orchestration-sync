# Development

```bash
python scripts/development_setup.py
source .venv/bin/activate
pip install -e ".[dev]"
python -m server
python -m client
pytest
```

TLS: `python scripts/generate_certificate.py`

Admin: `python scripts/create_admin.py --username ... --email ... --password ...`

Alembic: `alembic upgrade head` (the app also calls `create_all` on startup for SQLite convenience).

Logs: `logs/application.log`, `logs/security.log`, `logs/transfer.log`.

Do not commit `.env`, `certs/*.pem`, or `data/`.
