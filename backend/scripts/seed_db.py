"""Seed the database from the existing, explicitly-labelled demo data."""

import sys
from pathlib import Path

# Support the documented ``python scripts/seed_db.py`` invocation.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import get_session_factory, init_database
from app.db.seed import seed_database


def main() -> None:
    init_database()
    session = get_session_factory()()
    try:
        seed_database(session)
    finally:
        session.close()
    print("Seeded EV Pal database with demo-labelled source records.")


if __name__ == "__main__":
    main()
