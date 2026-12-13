"""ArenaDesk HTTP API - a multi-tenant booking service for sports facilities."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import (
    SESSION_COOKIE, SESSION_TTL_HOURS,
    create_session, delete_session, require_tenant, verify_password,
)
from .db import db, init_db
from .plans import PLANS
from .schemas import BookingIn, LoginIn, SlotIn, VenueIn
from .seed import seed_if_requested


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def slot_count(conn, tenant_id: str) -> int:
    """Return the number of slot rows currently stored for this tenant."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM slots WHERE tenant_id = ?", (tenant_id,)
    ).fetchone()
    return int(row["n"])


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    seed_if_requested()
    yield


app = FastAPI(
    title="SportSchedule", version="1.2.0",
    summary="Multi-tenant booking service for halls, courts and swimming pools.",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/me")
def get_me(tenant: dict = Depends(require_tenant)):
    plan = PLANS[tenant["plan"]]
    limit = plan["max_slots"]
    with db() as conn:
        used = slot_count(conn, tenant["id"])
        venues = conn.execute(
            "SELECT COUNT(*) AS n FROM venues WHERE tenant_id = ?", (tenant["id"],)
        ).fetchone()["n"]
        slots = conn.execute(
            "SELECT COUNT(*) AS n FROM slots WHERE tenant_id = ?", (tenant["id"],)
        ).fetchone()["n"]
        bookings = conn.execute(
            "SELECT COUNT(*) AS n FROM bookings WHERE tenant_id = ?", (tenant["id"],)
        ).fetchone()["n"]
    return {
        "user": {"id": tenant["user_id"], "email": tenant["email"]},
        "tenant_id": tenant["id"],
        "organisation": tenant["name"],
        "plan": tenant["plan"],
        "plan_display_name": plan["display_name"],
        "limit": {
            "metric": "current_slots",
            "limit": limit,
            "used": used,
            "remaining": max(0, limit - used),
        },
        "totals": {"venues": venues, "slots": slots, "bookings": bookings},
    }


# --------------------------------------------------------------------------- #
# Authentication
# --------------------------------------------------------------------------- #

@app.post("/auth/login")
def login(body: LoginIn, response: Response):
    with db(immediate=True) as conn:
        user = conn.execute(
            "SELECT u.id, u.email, u.password_hash, u.tenant_id, "
            "       t.name AS tenant_name, t.plan "
            "FROM users u JOIN tenants t ON t.id = u.tenant_id "
            "WHERE u.email = ?",
            (body.email.strip().lower(),),
        ).fetchone()
        if user is None or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(401, detail={
                "error": "invalid_credentials",
                "message": "Email or password is incorrect."})
        token, expires_at = create_session(conn, user["id"], user["tenant_id"])
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=SESSION_TTL_HOURS * 3600,
        httponly=True, samesite="lax", secure=False, path="/",
    )
    return {
        "user_id": user["id"], "email": user["email"],
        "tenant_id": user["tenant_id"], "organisation": user["tenant_name"],
        "plan": user["plan"], "expires_at": expires_at,
    }


@app.post("/auth/logout")
def logout(
    response: Response,
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    if session_token:
        with db(immediate=True) as conn:
            delete_session(conn, session_token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"status": "signed_out"}


# --------------------------------------------------------------------------- #
# Venues
# --------------------------------------------------------------------------- #

@app.post("/venues", status_code=201)
def create_venue(body: VenueIn, tenant: dict = Depends(require_tenant)):
    venue_id = new_id("vn")
    created = now_iso()
    with db() as conn:
        conn.execute(
            "INSERT INTO venues (id, tenant_id, name, kind, capacity, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (venue_id, tenant["id"], body.name, body.kind, body.capacity, created),
        )
    return {"id": venue_id, "tenant_id": tenant["id"], "name": body.name,
            "kind": body.kind, "capacity": body.capacity, "created_at": created}


@app.get("/venues")
def list_venues(tenant: dict = Depends(require_tenant)):
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, kind, capacity, created_at FROM venues "
            "WHERE tenant_id = ? ORDER BY name", (tenant["id"],),
        ).fetchall()
    venues = [dict(row) for row in rows]
    return {"count": len(venues), "venues": venues}


# --------------------------------------------------------------------------- #
# Slots - publish, list, delete
# --------------------------------------------------------------------------- #

@app.post("/slots", status_code=201)
def create_slot(
    body: SlotIn,
    response: Response,
    tenant: dict = Depends(require_tenant),
):
    plan = PLANS[tenant["plan"]]
    limit = plan["max_slots"]
    created = now_iso()

    with db(immediate=True) as conn:
        venue = conn.execute(
            "SELECT id, capacity FROM venues WHERE id = ? AND tenant_id = ?",
            (body.venue_id, tenant["id"]),
        ).fetchone()
        if venue is None:
            raise HTTPException(404, detail={
                "error": "not_found",
                "message": "Venue not found for this organisation."})

        used = slot_count(conn, tenant["id"])
        if used >= limit:
            raise HTTPException(
                429,
                headers={"X-Plan-Limit": str(limit), "X-Plan-Used": str(used)},
                detail={
                    "error": "plan_limit_exceeded",
                    "plan": tenant["plan"],
                    "limit": limit,
                    "used": used,
                    "message": (
                        f"Slot allowance reached ({used}/{limit} current slots). "
                        "Delete an open slot to free capacity, or upgrade to Pro "
                        "for 20 slots."
                    ),
                },
            )

        capacity = body.capacity if body.capacity is not None else int(venue["capacity"])
        slot_id = new_id("sl")
        conn.execute(
            "INSERT INTO slots "
            "(id, tenant_id, venue_id, starts_at, duration_minutes, capacity, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'open', ?)",
            (slot_id, tenant["id"], venue["id"], body.starts_at,
             body.duration_minutes, capacity, created),
        )
        used_after = used + 1

    response.headers["X-Plan-Limit"] = str(limit)
    response.headers["X-Plan-Used"] = str(used_after)
    response.headers["X-Plan-Remaining"] = str(max(0, limit - used_after))

    return {"id": slot_id, "tenant_id": tenant["id"], "venue_id": venue["id"],
            "starts_at": body.starts_at, "duration_minutes": body.duration_minutes,
            "capacity": capacity, "status": "open", "created_at": created}


@app.get("/slots")
def list_slots(venue_id: str | None = None, tenant: dict = Depends(require_tenant)):
    sql = ("SELECT id, venue_id, starts_at, duration_minutes, capacity, status, created_at "
           "FROM slots WHERE tenant_id = ?")
    params: list = [tenant["id"]]
    if venue_id:
        sql += " AND venue_id = ?"
        params.append(venue_id)
    sql += " ORDER BY starts_at"
    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
    slots = [dict(row) for row in rows]
    return {"count": len(slots), "slots": slots}


@app.delete("/slots/{slot_id}")
def delete_slot(
    slot_id: str,
    response: Response,
    tenant: dict = Depends(require_tenant),
):
    plan = PLANS[tenant["plan"]]
    limit = plan["max_slots"]
    with db(immediate=True) as conn:
        slot = conn.execute(
            "SELECT id, status FROM slots WHERE id = ? AND tenant_id = ?",
            (slot_id, tenant["id"]),
        ).fetchone()
        if slot is None:
            raise HTTPException(404, detail={
                "error": "not_found",
                "message": "Slot not found for this organisation."})
        if slot["status"] != "open":
            raise HTTPException(409, detail={
                "error": "slot_has_booking",
                "message": "Cannot delete a slot that already has a booking."})
        conn.execute("DELETE FROM slots WHERE id = ? AND tenant_id = ?",
                     (slot_id, tenant["id"]))
        used_after = slot_count(conn, tenant["id"])

    response.headers["X-Plan-Limit"] = str(limit)
    response.headers["X-Plan-Used"] = str(used_after)
    response.headers["X-Plan-Remaining"] = str(max(0, limit - used_after))
    return {"status": "deleted", "id": slot_id}


# --------------------------------------------------------------------------- #
# Bookings
# --------------------------------------------------------------------------- #

@app.post("/bookings", status_code=201)
def create_booking(body: BookingIn, tenant: dict = Depends(require_tenant)):
    created = now_iso()
    with db(immediate=True) as conn:
        slot = conn.execute(
            "SELECT id, venue_id, status, capacity FROM slots "
            "WHERE id = ? AND tenant_id = ?",
            (body.slot_id, tenant["id"]),
        ).fetchone()
        if slot is None:
            raise HTTPException(404, detail={
                "error": "not_found",
                "message": "Slot not found for this organisation."})
        if slot["status"] != "open":
            raise HTTPException(409, detail={
                "error": "slot_unavailable",
                "message": "This slot has already been booked."})
        if body.participants > slot["capacity"]:
            raise HTTPException(409, detail={
                "error": "capacity_exceeded",
                "capacity": slot["capacity"],
                "requested": body.participants,
                "message": "More participants than the venue slot allows."})

        booking_id = new_id("bk")
        conn.execute(
            "INSERT INTO bookings "
            "(id, tenant_id, slot_id, client_name, client_phone, participants, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'confirmed', ?)",
            (booking_id, tenant["id"], slot["id"], body.client_name,
             body.client_phone, body.participants, created),
        )
        conn.execute(
            "UPDATE slots SET status = 'booked' WHERE id = ? AND tenant_id = ?",
            (slot["id"], tenant["id"]),
        )
    return {"id": booking_id, "tenant_id": tenant["id"], "slot_id": slot["id"],
            "venue_id": slot["venue_id"], "client_name": body.client_name,
            "client_phone": body.client_phone, "participants": body.participants,
            "status": "confirmed", "created_at": created}


@app.get("/bookings")
def list_bookings(tenant: dict = Depends(require_tenant)):
    with db() as conn:
        rows = conn.execute(
            "SELECT id, slot_id, client_name, client_phone, participants, status, created_at "
            "FROM bookings WHERE tenant_id = ? ORDER BY created_at DESC",
            (tenant["id"],),
        ).fetchall()
    bookings = [dict(row) for row in rows]
    return {"count": len(bookings), "bookings": bookings}


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str, tenant: dict = Depends(require_tenant)):
    with db() as conn:
        row = conn.execute(
            "SELECT id, slot_id, client_name, client_phone, participants, status, created_at "
            "FROM bookings WHERE id = ? AND tenant_id = ?",
            (booking_id, tenant["id"]),
        ).fetchone()
    if row is None:
        raise HTTPException(404, detail={
            "error": "not_found",
            "message": "Booking not found for this organisation."})
    return dict(row)


# --------------------------------------------------------------------------- #
# Web UI
# --------------------------------------------------------------------------- #

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app.mount("/ui", StaticFiles(directory=STATIC_DIR, html=True), name="ui")


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse(url="/ui/")