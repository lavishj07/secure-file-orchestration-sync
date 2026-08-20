#!/usr/bin/env python3
"""Create an administrator account."""

from __future__ import annotations

import argparse
import asyncio

from server.config import get_settings
from server.db import create_engine, init_db, session_factory
from server.models import User
from server.security.passwords import hash_password, password_strength
from shared.constants import Role


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    score, label = password_strength(args.password)
    if score < 3:
        raise SystemExit(f"Password is {label}. Choose a stronger password.")
    settings = get_settings()
    engine = create_engine(settings)
    await init_db(engine)
    factory = session_factory(engine)
    async with factory() as session:
        user = User(
            username=args.username,
            email=args.email,
            password_hash=hash_password(args.password),
            role=Role.ADMIN,
        )
        session.add(user)
        await session.commit()
        print(f"Created admin {user.username} ({user.id})")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
