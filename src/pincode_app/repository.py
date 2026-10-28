import csv
import logging
from pathlib import Path
import sqlite3
from typing import Any, Dict, List, Optional
import httpx
from app.core.database import get_db_connection, load_json_dataset
from app.utils.formatters import clean_coordinate
from app.modules.postal_code.models import (
    POST_OFFICES_TABLE,
    POST_OFFICE_COLUMNS,
    CREATE_POST_OFFICES_TABLE,
    CREATE_PINCODE_INDEX,
)

logger = logging.getLogger(__name__)


class PostalCodeRepository:
    """Local data access: SQLite post office table + LGD JSON dataset."""

    def __init__(self, csv_path: Path, db_path: Path, lgd_path: Path):
        self.csv_path = csv_path
        self.db_path = db_path
        self._init_db()
        self._lgd_dataset: Dict[str, Any] = load_json_dataset(lgd_path)

    def _init_db(self) -> None:
        if not self.csv_path.exists():
            return

        conn = sqlite3.connect(str(self.db_path))
        try:
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute(CREATE_POST_OFFICES_TABLE)
            cur.execute(CREATE_PINCODE_INDEX)
            conn.commit()

            cur.execute(f"SELECT COUNT(*) FROM {POST_OFFICES_TABLE}")
            count = cur.fetchone()[0]

            if count == 0:
                with open(self.csv_path, "r", encoding="utf-8", errors="replace") as f:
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
                placeholders = ", ".join("?" for _ in POST_OFFICE_COLUMNS)
                cur.executemany(
                    f"INSERT INTO {POST_OFFICES_TABLE} ({', '.join(POST_OFFICE_COLUMNS)}) VALUES ({placeholders})",
                    rows,
                )
                conn.commit()
                logger.info("Imported %d rows from %s into %s", len(rows), self.csv_path, self.db_path)
        finally:
            conn.close()

    def get_post_offices(self, pincode: str) -> List[sqlite3.Row]:
        conn = get_db_connection(self.db_path)
        try:
            cur = conn.cursor()
            cur.execute(
                f"""SELECT officename, officetype, delivery, district, statename,
                           divisionname, regionname, circlename, latitude, longitude
                    FROM {POST_OFFICES_TABLE} WHERE pincode = ?""",
                (pincode,),
            )
            return cur.fetchall()
        finally:
            conn.close()

    def get_lgd_record(self, pincode: str) -> Dict[str, Any]:
        return self._lgd_dataset.get(pincode, {})


class IndiaPostRepository:
    """External data access: India Post pincode API."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self._client: Optional[httpx.AsyncClient] = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=5.0),
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
                headers={"User-Agent": "ScaleezyLogistics/1.0"},
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def fetch_pincode(self, pincode: str) -> Optional[Dict[str, Any]]:
        """Return the raw first result item when India Post reports Success, else None."""
        url = f"{self.base_url}/{pincode}"
        client = await self._get_client()

        try:
            response = await client.get(url)
        except httpx.RequestError as exc:
            logger.error("Network error when calling external postal API for %s: %s", pincode, exc)
            raise RuntimeError(f"Unable to reach external postal service provider: {exc}") from exc

        if response.status_code != 200:
            logger.error("External postal API returned HTTP %s for %s", response.status_code, pincode)
            raise RuntimeError(f"External postal service returned HTTP status {response.status_code}")

        try:
            payload = response.json()
        except Exception as exc:
            logger.error("Failed to parse JSON response from external postal API: %s", exc)
            raise RuntimeError("Invalid response received from external postal service") from exc

        if not payload or not isinstance(payload, list) or len(payload) == 0:
            return None

        result_item = payload[0]
        if result_item.get("Status") != "Success" or not result_item.get("PostOffice"):
            return None

        return result_item
