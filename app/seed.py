"""Demo tenants, venues and user accounts, with idempotent seeding."""

import os
import uuid
from datetime import datetime, timezone

from .auth import hash_password
from .db import db, init_db


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


DEMO = (
    {
        "tenant": {"id": "tn_nevskaya", "name": "Nevskaya Volna", "plan": "starter"},
        "venues": [
            {"id": "vn_nevskaya_hall",   "name": "Nevskaya Volna Main Hall", "kind": "hall", "capacity": 50},
            {"id": "vn_nevskaya_pool50", "name": "Nevskaya Volna 50m Pool",  "kind": "pool", "capacity": 80},
            {"id": "vn_nevskaya_pool25", "name": "Nevskaya Volna 25m Pool",  "kind": "pool", "capacity": 40},
        ],
        "user": {"email": "nevskaya_volna@mail.ru", "password": "nevskaya-demo-pass-1"},
    },
    {
        "tenant": {"id": "tn_ekran", "name": "Ekran Sports Centre", "plan": "pro"},
        "venues": [
            {"id": "vn_ekran_hall",   "name": "Ekran Main Hall",   "kind": "hall",  "capacity": 60},
            {"id": "vn_ekran_pool50", "name": "Ekran 50m Pool",    "kind": "pool",  "capacity": 90},
            {"id": "vn_ekran_court",  "name": "Ekran Indoor Court", "kind": "court", "capacity": 30},
        ],
        "user": {"email": "ekran@mail.ru", "password": "ekran-demo-pass-2"},
    },
)


def seed() -> None:
    init_db()
    created = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with db() as conn:
        for item in DEMO:
            tid = item["tenant"]["id"]

            conn.execute(
                "DELETE FROM sessions WHERE user_id IN "
                "(SELECT id FROM users WHERE tenant_id = ?)", (tid,))
            conn.execute("DELETE FROM users WHERE tenant_id = ?", (tid,))
            conn.execute("DELETE FROM bookings WHERE tenant_id = ?", (tid,))
            conn.execute("DELETE FROM slots WHERE tenant_id = ?", (tid,))
            conn.execute("DELETE FROM venues WHERE tenant_id = ?", (tid,))

            conn.execute(
                "INSERT INTO tenants (id, name, plan, created_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, plan = excluded.plan",
                (tid, item["tenant"]["name"], item["tenant"]["plan"], created),
            )

            for v in item["venues"]:
                conn.execute(
                    "INSERT INTO venues (id, tenant_id, name, kind, capacity, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (v["id"], tid, v["name"], v["kind"], v["capacity"], created),
                )

            u = item["user"]
            conn.execute(
                "INSERT INTO users (id, tenant_id, email, password_hash, role, created_at) "
                "VALUES (?, ?, ?, ?, 'owner', ?)",
                (new_id("usr"), tid, u["email"].lower(),
                 hash_password(u["password"]), created),
            )

    print("Seeded tenants and users:")
    for item in DEMO:
        u = item["user"]
        print(f"  {item['tenant']['name']:<22} plan={item['tenant']['plan']:<8} "
              f"login={u['email']} password={u['password']}")
        for v in item["venues"]:
            print(f"    venue: {v['name']} ({v['kind']}, capacity {v['capacity']})")


def seed_if_requested() -> None:
    if os.environ.get("SPORTSCHEDULE_SEED", "0").lower() in ("1", "true", "yes"):
        seed()


if __name__ == "__main__":
    seed()