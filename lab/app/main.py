from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
import sqlite3

from .auth import get_identity
from .db import get_conn, init_db
from .seed import seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed()
    yield


app = FastAPI(title="Multi-tenant Course Enrollment Service", lifespan=lifespan)


# ---------- schemas ----------

class CourseIn(BaseModel):
    title: str
    description: str = ""


class StudentIn(BaseModel):
    name: str
    email: str


class EnrollmentIn(BaseModel):
    course_id: int
    student_id: int


class GradeIn(BaseModel):
    grade: str


# ---------- helpers ----------

def log_audit(conn: sqlite3.Connection, tenant_id: Optional[str], action: str, detail: str = "") -> None:
    conn.execute(
        "INSERT INTO audit_log(tenant_id, action, detail) VALUES (?,?,?)",
        (tenant_id, action, detail),
    )


# ---------- endpoints ----------

@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def me(identity: dict = Depends(get_identity)):
    return identity


@app.post("/courses", status_code=201)
def create_course(body: CourseIn, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        tenant = conn.execute(
            "SELECT plan, course_limit FROM tenants WHERE id = ?", (tid,)
        ).fetchone()
        if tenant is None:
            raise HTTPException(status_code=401, detail="Tenant not found")

        current = conn.execute(
            "SELECT COUNT(*) FROM courses WHERE tenant_id = ? AND status = 'active'",
            (tid,),
        ).fetchone()[0]

        if current >= tenant["course_limit"]:
            log_audit(conn, tid, "PLAN_LIMIT_REACHED",
                      f"plan={tenant['plan']} limit={tenant['course_limit']}")
            conn.commit()
            raise HTTPException(
                status_code=402,
                detail={
                    "error": "PLAN_LIMIT_REACHED",
                    "plan": tenant["plan"],
                    "limit": tenant["course_limit"],
                    "current": current,
                },
            )

        cur = conn.execute(
            "INSERT INTO courses(tenant_id, teacher_name, title, description) "
            "VALUES (?,?,?,?)",
            (tid, identity["teacher_name"], body.title, body.description),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM courses WHERE id = ? AND tenant_id = ?",
            (cur.lastrowid, tid),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.get("/courses")
def list_courses(identity: dict = Depends(get_identity)):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM courses WHERE tenant_id = ? ORDER BY id",
            (identity["tenant_id"],),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/courses/{course_id}")
def get_course(course_id: int, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM courses WHERE id = ? AND tenant_id = ?",
            (course_id, tid),
        ).fetchone()
        if row is None:
            # exists under another tenant? log internally, still 404 externally
            other = conn.execute(
                "SELECT tenant_id FROM courses WHERE id = ?", (course_id,)
            ).fetchone()
            if other is not None and other["tenant_id"] != tid:
                log_audit(conn, tid, "CROSS_TENANT_COURSE_READ",
                          f"course_id={course_id} owner={other['tenant_id']}")
                conn.commit()
            raise HTTPException(status_code=404, detail="Course not found")
        return dict(row)
    finally:
        conn.close()


@app.post("/students", status_code=201)
def create_student(body: StudentIn, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO students(tenant_id, teacher_name, name, email) "
            "VALUES (?,?,?,?)",
            (tid, identity["teacher_name"], body.name, body.email),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM students WHERE id = ? AND tenant_id = ?",
            (cur.lastrowid, tid),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.get("/students")
def list_students(identity: dict = Depends(get_identity)):
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM students WHERE tenant_id = ? ORDER BY id",
            (identity["tenant_id"],),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/students/{student_id}")
def get_student(student_id: int, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM students WHERE id = ? AND tenant_id = ?",
            (student_id, tid),
        ).fetchone()
        if row is None:
            other = conn.execute(
                "SELECT tenant_id FROM students WHERE id = ?", (student_id,)
            ).fetchone()
            if other is not None and other["tenant_id"] != tid:
                log_audit(conn, tid, "CROSS_TENANT_STUDENT_READ",
                          f"student_id={student_id} owner={other['tenant_id']}")
                conn.commit()
            raise HTTPException(status_code=404, detail="Student not found")
        return dict(row)
    finally:
        conn.close()


@app.post("/enrollments", status_code=201)
def create_enrollment(body: EnrollmentIn, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        course = conn.execute(
            "SELECT id FROM courses WHERE id = ? AND tenant_id = ?",
            (body.course_id, tid),
        ).fetchone()
        if course is None:
            raise HTTPException(status_code=404, detail="Course not found")
        student = conn.execute(
            "SELECT id FROM students WHERE id = ? AND tenant_id = ?",
            (body.student_id, tid),
        ).fetchone()
        if student is None:
            raise HTTPException(status_code=404, detail="Student not found")
        try:
            cur = conn.execute(
                "INSERT INTO enrollments(tenant_id, course_id, student_id) VALUES (?,?,?)",
                (tid, body.course_id, body.student_id),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Student already enrolled")
        conn.commit()
        row = conn.execute(
            "SELECT * FROM enrollments WHERE id = ? AND tenant_id = ?",
            (cur.lastrowid, tid),
        ).fetchone()
        return dict(row)
    finally:
        conn.close()


@app.patch("/enrollments/{enrollment_id}/grade")
def set_grade(enrollment_id: int, body: GradeIn, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT id FROM enrollments WHERE id = ? AND tenant_id = ?",
            (enrollment_id, tid),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Enrollment not found")
        conn.execute(
            "UPDATE enrollments SET grade = ? WHERE id = ? AND tenant_id = ?",
            (body.grade, enrollment_id, tid),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM enrollments WHERE id = ? AND tenant_id = ?",
            (enrollment_id, tid),
        ).fetchone()
        return dict(updated)
    finally:
        conn.close()


@app.get("/courses/{course_id}/roster")
def roster(course_id: int, identity: dict = Depends(get_identity)):
    tid = identity["tenant_id"]
    conn = get_conn()
    try:
        course = conn.execute(
            "SELECT id FROM courses WHERE id = ? AND tenant_id = ?",
            (course_id, tid),
        ).fetchone()
        if course is None:
            raise HTTPException(status_code=404, detail="Course not found")
        rows = conn.execute(
            """
            SELECT e.id AS enrollment_id,
                   s.id AS student_id,
                   s.name, s.email,
                   e.grade
            FROM enrollments e
            JOIN students s ON s.id = e.student_id
            WHERE e.course_id = ? AND e.tenant_id = ? AND s.tenant_id = ?
            ORDER BY s.name
            """,
            (course_id, tid, tid),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()