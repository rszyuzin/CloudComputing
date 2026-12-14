from .db import get_conn


def seed() -> None:
    """Idempotent seed: tenants A/B and their bearer tokens."""
    conn = get_conn()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO tenants(id, name, plan, course_limit) VALUES (?,?,?,?)",
            ("A", "University A", "Trial", 3),
        )
        conn.execute(
            "INSERT OR IGNORE INTO tenants(id, name, plan, course_limit) VALUES (?,?,?,?)",
            ("B", "University B", "University", 10),
        )
        conn.execute(
            "INSERT OR IGNORE INTO api_tokens(token, tenant_id, teacher_name) VALUES (?,?,?)",
            ("token-tenant-a", "A", "Dr. Alice (Univ A)"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO api_tokens(token, tenant_id, teacher_name) VALUES (?,?,?)",
            ("token-tenant-b", "B", "Dr. Bob (Univ B)"),
        )
        conn.commit()
    finally:
        conn.close()