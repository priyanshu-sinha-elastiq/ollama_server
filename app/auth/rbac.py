"""RBAC vocabulary: admin permissions, built-in roles, and API-key scopes.

Permissions guard the control plane (/admin/*); scopes guard the data plane (/v1/*).
A permission is "resource:action". A role's permission list may contain exact
permissions, "resource:*", or the global wildcard "*".
"""

from __future__ import annotations

# ---------- Admin permissions (control plane) -------------------------------------------

PERM_KEYS_READ = "keys:read"
PERM_KEYS_WRITE = "keys:write"
PERM_STATS_READ = "stats:read"
PERM_REQUESTS_READ = "requests:read"
PERM_BATCHES_READ = "batches:read"
PERM_CACHE_FLUSH = "cache:flush"
PERM_USERS_READ = "users:read"
PERM_USERS_WRITE = "users:write"
PERM_ROLES_READ = "roles:read"
PERM_ROLES_WRITE = "roles:write"
PERM_LIVE_READ = "live:read"

ALL_PERMISSIONS: list[str] = [
    PERM_KEYS_READ,
    PERM_KEYS_WRITE,
    PERM_STATS_READ,
    PERM_REQUESTS_READ,
    PERM_BATCHES_READ,
    PERM_CACHE_FLUSH,
    PERM_USERS_READ,
    PERM_USERS_WRITE,
    PERM_ROLES_READ,
    PERM_ROLES_WRITE,
    PERM_LIVE_READ,
]


def has_permission(granted: list[str] | None, required: str) -> bool:
    """True if `required` is covered by the granted list ("*" and "resource:*" wildcards)."""
    if not granted:
        return False
    if "*" in granted or required in granted:
        return True
    resource = required.split(":", 1)[0]
    return f"{resource}:*" in granted


# ---------- Built-in roles ---------------------------------------------------------------

BUILTIN_ROLES: dict[str, dict] = {
    "admin": {
        "name": "Administrator",
        "description": "Full access, including user and role management.",
        "permissions": ["*"],
    },
    "operator": {
        "name": "Operator",
        "description": "Manage API keys and cache; view all analytics. No user/role management.",
        "permissions": [
            PERM_KEYS_READ,
            PERM_KEYS_WRITE,
            PERM_CACHE_FLUSH,
            PERM_STATS_READ,
            PERM_REQUESTS_READ,
            PERM_BATCHES_READ,
            PERM_LIVE_READ,
        ],
    },
    "viewer": {
        "name": "Viewer",
        "description": "Read-only access to analytics, requests, batches, and the live feed.",
        "permissions": [
            PERM_STATS_READ,
            PERM_REQUESTS_READ,
            PERM_BATCHES_READ,
            PERM_LIVE_READ,
            PERM_KEYS_READ,
        ],
    },
}


# ---------- API-key scopes (data plane) ---------------------------------------------------

SCOPE_CHAT = "chat"
SCOPE_EMBEDDINGS = "embeddings"
SCOPE_MODELS = "models"
SCOPE_BATCHES = "batches"

ALL_SCOPES: list[str] = [SCOPE_CHAT, SCOPE_EMBEDDINGS, SCOPE_MODELS, SCOPE_BATCHES]


def has_scope(granted: list[str] | None, required: str) -> bool:
    """API-key scopes: null/empty = unrestricted (back-compat with pre-RBAC keys)."""
    if not granted:
        return True
    return required in granted or "*" in granted
