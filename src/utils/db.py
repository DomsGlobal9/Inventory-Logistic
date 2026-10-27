import csv
import json
import logging
from pathlib import Path
import sqlite3
from typing import Any, Dict
from src.utils.formatters import clean_coordinate

logger = logging.getLogger(__name__)


def init_country_pincode_db(csv_path: Path, db_path: Path) -> None:
    if not csv_path.exists():
        return

    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA synchronous=NORMAL;")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS post_offices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pincode TEXT NOT NULL,
                officename TEXT NOT NULL,
                officetype TEXT,
                delivery TEXT,
                district TEXT,
                statename TEXT,
                divisionname TEXT,
                regionname TEXT,
                circlename TEXT,
                latitude TEXT,
                longitude TEXT
            );
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_pincode ON post_offices(pincode);")
        conn.commit()

        cur.execute("SELECT COUNT(*) FROM post_offices")
        count = cur.fetchone()[0]

        if count == 0:
            with open(csv_path, "r", encoding="utf-8", errors="replace") as f:
                reader = csv.DictReader(f)
                rows = [
                    (
                        r["pincode"].strip(),
                        r["officename"].strip(),
                        r["officetype"].strip(),
                        r["delivery"].strip(),
                        r["district"].strip(),
                        r["statename"].strip(),
                        r["divisionname"].strip(),
                        r["regionname"].strip(),
                        r["circlename"].strip(),
                        clean_coordinate(r.get("latitude")),
                        clean_coordinate(r.get("longitude")),
                    )
                    for r in reader
                ]
            cur.executemany(
                """INSERT INTO post_offices (
                    pincode, officename, officetype, delivery, district, statename,
                    divisionname, regionname, circlename, latitude, longitude
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                rows,
            )
            conn.commit()
            logger.info("Imported %d rows from %s into %s", len(rows), csv_path, db_path)
    finally:
        conn.close()


def get_db_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    return conn


def load_json_dataset(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}
