import json
import time

"""Role based permissions. Format: '<resource>.<read|write|delete>'."""

RESOURCES = ["cases", "clients", "tasks", "hearings", "notices", "documents", "watch", "monitoring", "intelligence", "connections", "users"]
ALL_PERMS = sorted(f"{r}.{a}" for r in RESOURCES for a in ("read", "write", "delete"))
READ_ALL = {f"{r}.read" for r in RESOURCES if r != "users"}

ROLE_PERMS: dict[str, set[str]] = {
    "Admin": set(ALL_PERMS),
    "Advocate": READ_ALL | {"cases.write", "clients.write", "tasks.write", "tasks.delete", "hearings.write", "hearings.delete",
                            "notices.write", "documents.write", "documents.delete", "watch.write", "monitoring.write", "intelligence.write"},
    "Junior": READ_ALL | {"cases.write", "clients.write", "tasks.write", "hearings.write", "notices.write", "documents.write", "watch.write"},
    "Clerk": READ_ALL | {"tasks.write", "hearings.write", "notices.write", "documents.write"},
    "Client": {"cases.read", "hearings.read", "documents.read", "notices.read"},
}
ROLES = list(ROLE_PERMS)

# Rows shown in the Account access page
MATRIX = [("View cases", "cases.read"), ("Add / edit cases", "cases.write"), ("Delete cases", "cases.delete"),
          ("Manage clients", "clients.write"), ("Manage connections", "connections.write"), ("Manage users", "users.write")]


def has_perm(role: str, perm: str) -> bool:
    return perm in ROLE_PERMS.get(role, set())


DEFAULT_ROLE_PERMS: dict[str, set[str]] = {k: set(v) for k, v in ROLE_PERMS.items()}
PERMS_CACHE_TTL = 30.0
_perms_loaded_at = 0.0


def apply_role_perms(overrides: dict[str, list[str]]) -> None:
    for role, default_perms in DEFAULT_ROLE_PERMS.items():
        ROLE_PERMS[role] = set(default_perms)
    for role, perms in overrides.items():
        if role in ROLE_PERMS and role != "Admin":
            ROLE_PERMS[role] = {p for p in perms if p in ALL_PERMS}


def export_role_perms() -> dict[str, list[str]]:
    return {r: sorted(p) for r, p in ROLE_PERMS.items() if r != "Admin"}


def invalidate_perms_cache() -> None:
    global _perms_loaded_at
    _perms_loaded_at = 0.0


def refresh_role_perms(db, force: bool = False) -> None:
    global _perms_loaded_at
    now = time.monotonic()
    if not force and _perms_loaded_at and (now - _perms_loaded_at) < PERMS_CACHE_TTL:
        return
    from app.models.monitoring import AppSetting
    row = db.get(AppSetting, "role_permissions")
    if row and row.value:
        try:
            apply_role_perms(json.loads(row.value))
        except json.JSONDecodeError:
            pass
    _perms_loaded_at = now
