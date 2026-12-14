from fastapi import HTTPException, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .db import get_conn

bearer_scheme = HTTPBearer(auto_error=False)


def get_identity(
    creds: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
) -> dict:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = creds.credentials
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT tenant_id, teacher_name FROM api_tokens WHERE token = ?",
            (token,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    return {"tenant_id": row["tenant_id"], "teacher_name": row["teacher_name"]}