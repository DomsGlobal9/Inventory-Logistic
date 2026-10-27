import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
from src.config.env_config import settings
from src.utils import (
    format_name,
    init_country_pincode_db,
    get_db_connection,
    load_json_dataset,
    ExternalPostalClient,
)

logger = logging.getLogger(__name__)


class PostalCodeService:
    EXTERNAL_BASE_URL = settings.EXTERNAL_BASE_URL

    def __init__(self, csv_path: Optional[str] = None):
        project_root = Path(__file__).resolve().parents[2]
        self.csv_path = Path(csv_path) if csv_path else project_root / "csv" / "country-pin-code.csv"
        self.db_path = self.csv_path.parent / "country-pin-code.sqlite"
        init_country_pincode_db(self.csv_path, self.db_path)

        lgd_path = project_root / "json" / "india-postal-by-pincode.json"
        if not lgd_path.exists():
            lgd_path = project_root.parent / "india-postal-pincode-dataset" / "json" / "india-postal-by-pincode.json"
        self._lgd_dataset: Dict[str, Any] = load_json_dataset(lgd_path)

        self._external_client = ExternalPostalClient(self.EXTERNAL_BASE_URL)

    async def close(self) -> None:
        await self._external_client.close()

    def _extract_lgd_metadata(self, pincode: str) -> dict:
        lgd_record = self._lgd_dataset.get(pincode, {})
        state_lgd = lgd_record.get("stateLGD") or None
        district_lgd = None
        raw_districts = lgd_record.get("districts") or []
        lgd_district_names: List[str] = []
        all_blocks: List[str] = []

        for d in raw_districts:
            d_name = format_name(d.get("district"))
            if d_name and d_name not in lgd_district_names:
                lgd_district_names.append(d_name)
            if not district_lgd and d.get("districtLGD"):
                district_lgd = str(d.get("districtLGD")).strip()
            for b in d.get("blocks", []):
                if b and str(b).strip().upper() != "NA":
                    b_fmt = format_name(b)
                    if b_fmt and b_fmt not in all_blocks:
                        all_blocks.append(b_fmt)

        return {
            "state": format_name(lgd_record.get("state")),
            "state_lgd": state_lgd,
            "district_lgd": district_lgd,
            "districts": lgd_district_names if len(lgd_district_names) > 1 else None,
            "primary_district": lgd_district_names[0] if lgd_district_names else None,
            "block": all_blocks[0] if all_blocks else None,
            "blocks": all_blocks if all_blocks else None,
        }

    def get_internal_details(self, pincode: str) -> Optional[dict]:
        conn = get_db_connection(self.db_path)
        try:
            cur = conn.cursor()
            cur.execute(
                """SELECT officename, officetype, delivery, district, statename,
                          divisionname, regionname, circlename, latitude, longitude
                   FROM post_offices WHERE pincode = ?""",
                (pincode,),
            )
            rows = cur.fetchall()
        finally:
            conn.close()

        lgd_info = self._extract_lgd_metadata(pincode)

        if rows:
            primary_row = rows[0]
            primary_district = format_name(primary_row["district"])
            primary_state = format_name(primary_row["statename"])

            post_offices: List[Dict[str, Any]] = []
            distinct_districts: List[str] = []

            for r in rows:
                dist_title = format_name(r["district"])
                if dist_title and dist_title not in distinct_districts:
                    distinct_districts.append(dist_title)

                post_offices.append({
                    "name": r["officename"],
                    "branch_type": r["officetype"],
                    "delivery_status": r["delivery"],
                    "circle": format_name(r["circlename"]),
                    "district": dist_title,
                    "division": format_name(r["divisionname"]),
                    "region": format_name(r["regionname"]),
                    "block": lgd_info["block"],
                    "state": format_name(r["statename"]),
                    "country": "India",
                    "pincode": pincode,
                    "latitude": r["latitude"],
                    "longitude": r["longitude"],
                })

            districts_list = distinct_districts if len(distinct_districts) > 1 else lgd_info["districts"]

            return {
                "pincode": pincode,
                "state": primary_state,
                "district": primary_district,
                "country": "India",
                "block": lgd_info["block"],
                "blocks": lgd_info["blocks"],
                "state_lgd": lgd_info["state_lgd"],
                "district_lgd": lgd_info["district_lgd"],
                "districts": districts_list,
                "total_offices": len(post_offices),
                "post_offices": post_offices,
                "message": f"Found {len(post_offices)} post office branch(es) in internal dataset",
                "source": "internal",
            }

        if lgd_info["state"]:
            return {
                "pincode": pincode,
                "state": lgd_info["state"],
                "district": lgd_info["primary_district"],
                "country": "India",
                "block": lgd_info["block"],
                "blocks": lgd_info["blocks"],
                "state_lgd": lgd_info["state_lgd"],
                "district_lgd": lgd_info["district_lgd"],
                "districts": lgd_info["districts"],
                "total_offices": None,
                "post_offices": None,
                "message": f"Found in internal dataset ({len(lgd_info['blocks'] or [])} block/area mapping(s))",
                "source": "internal",
            }

        return None

    async def get_external_details(self, pincode: str) -> Optional[dict]:
        return await self._external_client.fetch_pincode_details(pincode)

    async def get_pincode_details(self, pincode: str, source: str = "internal") -> Optional[dict]:
        normalized_source = source.strip().lower()
        if normalized_source == "external":
            return await self.get_external_details(pincode)
        elif normalized_source == "internal":
            return self.get_internal_details(pincode)
        else:
            raise ValueError(f"Invalid source '{source}'. Expected 'internal' or 'external'.")


postal_code_service = PostalCodeService()
