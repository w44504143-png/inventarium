"""Configurable stability/soak validation for the local database services."""
import argparse
import json
import sqlite3
import sys
import tempfile
import time
import tracemalloc
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from auth import AuthService
from decision_service import DecisionRequest, DecisionService
from schema_migrations import ensure_schema


def run(duration_seconds: float, minimum_iterations: int) -> dict:
    started = time.monotonic()
    tracemalloc.start()
    with tempfile.TemporaryDirectory() as temp:
        database = Path(temp) / "soak.db"
        con = sqlite3.connect(database)
        con.row_factory = lambda cursor, row: {
            column[0]: row[index] for index, column in enumerate(cursor.description)
        }
        con.executescript((ROOT / "sql" / "init.sql").read_text(encoding="utf-8"))
        ensure_schema(con)
        auth = AuthService(con)
        admin = auth.authenticate("admin", "Admin@123")
        auth.change_password(admin["user_id"], "SoakTest123")
        con.commit()
        service = DecisionService(con)
        request = DecisionRequest("稳定性验收", 1, date.today().isoformat())
        iterations = 0
        authentications = 0
        while iterations < minimum_iterations or time.monotonic() - started < duration_seconds:
            if iterations % 100 == 0:
                self_user = auth.authenticate("admin", "SoakTest123")
                authentications += 1
                if not self_user:
                    raise RuntimeError("Repeated authentication failed")
            service.candidate_catalog()
            service.calculate(request)
            con.rollback()  # Keep the soak database bounded while exercising writes.
            con.execute("SELECT COUNT(*) FROM products").fetchone()
            iterations += 1
        integrity = con.execute("PRAGMA integrity_check").fetchone()
        foreign_keys = con.execute("PRAGMA foreign_key_check").fetchall()
        con.close()
    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    elapsed = time.monotonic() - started
    return {
        "status": "PASS" if list(integrity.values())[0] == "ok" and not foreign_keys else "FAIL",
        "duration_seconds": round(elapsed, 3),
        "iterations": iterations,
        "password_authentications": authentications,
        "iterations_per_second": round(iterations / elapsed, 2),
        "peak_memory_mib": round(peak / 1024 / 1024, 3),
        "database_integrity": list(integrity.values())[0],
        "foreign_key_errors": len(foreign_keys),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--iterations", type=int, default=5000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.seconds, args.iterations)
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    raise SystemExit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
