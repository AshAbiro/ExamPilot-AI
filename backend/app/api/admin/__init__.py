"""Administrative API (/api/v1/admin).

Mounted only when ``EXAMPILOT_ADMIN_API_ENABLED=true``. Every endpoint needs a
bearer token (see ``python -m app.cli admin-token create``) with a sufficient
role, and by default only loopback clients are accepted.
"""
