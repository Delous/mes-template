import asyncio
import os
import sys

from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.db.models.user import User
from app.db.models.warehouse import DEFAULT_WAREHOUSE_NAME, Warehouse
from app.db.session import SessionMaker


password_hash = PasswordHash.recommended()


async def main():
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD")
    full_name = os.getenv("ADMIN_FULL_NAME", "Администратор")

    if not password:
        print("ADMIN_PASSWORD is required", file=sys.stderr)
        raise SystemExit(1)

    async with SessionMaker.begin() as session:
        await session.execute(
            insert(Warehouse).values(name=DEFAULT_WAREHOUSE_NAME)
            .on_conflict_do_nothing(index_elements=[Warehouse.name])
        )
        result = await session.execute(
            select(User).where(User.username == username)
        )
        existing = result.scalar_one_or_none()

        if existing:
            print(f"Admin already exists: {username}")
            return

        admin = User(
            username=username,
            full_name=full_name,
            hashed_password=password_hash.hash(password),
            role="admin",
        )

        session.add(admin)

        print(f"Created admin: {username}")


if __name__ == "__main__":
    asyncio.run(main())
