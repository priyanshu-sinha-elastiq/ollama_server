import logging

from sqlalchemy import select, text

from app.auth.passwords import hash_password
from app.auth.rbac import BUILTIN_ROLES
from app.config import get_settings
from app.db.models import Base, Role, User
from app.db.session import SessionLocal, engine

log = logging.getLogger("ollama_server.init_db")

# Additive columns for tables that predate create_all picking them up.
_MIGRATIONS = [
    "ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS scopes JSON",
]


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        for stmt in _MIGRATIONS:
            await conn.execute(text(stmt))
    await _seed_rbac()


async def _seed_rbac() -> None:
    """Idempotent: upsert built-in roles; bootstrap an admin user if no users exist."""
    settings = get_settings()
    async with SessionLocal() as session:
        for slug, spec in BUILTIN_ROLES.items():
            role = await session.get(Role, slug)
            if role is None:
                session.add(
                    Role(
                        id=slug,
                        name=spec["name"],
                        description=spec["description"],
                        permissions=spec["permissions"],
                        built_in=True,
                    )
                )
            else:
                # keep built-in role definitions current with the code
                role.name = spec["name"]
                role.description = spec["description"]
                role.permissions = spec["permissions"]
                role.built_in = True

        any_user = (await session.execute(select(User.id).limit(1))).scalar_one_or_none()
        if any_user is None:
            session.add(
                User(
                    username="admin",
                    password_hash=hash_password(settings.admin_password),
                    role_id="admin",
                )
            )
            log.info("bootstrapped 'admin' user from ADMIN_PASSWORD")

        await session.commit()
