"""Sets the password of one account from the computer that runs the system: for the first administrator, or when nobody can sign in.

    docker compose exec backend python -m app.set_password admin
"""
import asyncio
from getpass import getpass
import sys

from sqlalchemy import select

from app.api.v1.auth import check_password_strength, revoke_sessions
from app.core.database import AsyncSessionLocal
from app.core.exceptions import AppError
from app.core.security import hash_password
from app.models.iam_mnu_prc import User
from app.services.common import record_audit_event


async def set_password(db, login_name: str, password: str) -> None:
    user = (await db.execute(select(User).where(User.login_name == login_name))).scalars().first()
    if user is None:
        raise AppError(404, "NOT_FOUND", f"There is no account named '{login_name}'.")
    check_password_strength(password)
    user.password_hash, user.must_change_password = hash_password(password), False
    user.enabled, user.failed_attempts, user.locked_until = True, 0, None
    user.row_version += 1
    await revoke_sessions(db, user.id)
    await record_audit_event(db, user.tenant_id, "server console", "PASSWORD_RESET", str(user.id), {"login_name": user.login_name})
    await db.commit()


async def main() -> int:
    login_name = sys.argv[1] if len(sys.argv) > 1 else "admin"
    print(f"New password for '{login_name}': at least 8 characters, with letters and digits. Nothing shows while you type.")
    password = getpass("New password: ")
    if password != getpass("Again: "):
        print("The two are not the same. Nothing was changed.")
        return 1
    try:
        async with AsyncSessionLocal() as db:
            await set_password(db, login_name, password)
    except AppError as err:
        print(f"{err.message} Nothing was changed.")
        return 1
    print(f"Done. Sign in as '{login_name}' with the new password.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
