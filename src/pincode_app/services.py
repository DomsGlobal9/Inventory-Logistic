import logging
from typing import Any, Dict, List, Optional
from app.core.config import settings, PROJECT_ROOT, RESOURCES_DIR
from app.utils.formatters import format_name
from app.modules.postal_code.repository import PostalCodeRepository, IndiaPostRepository

logger = logging.getLogger(__name__)


class PostalCodeService:
    def __init__(
        self,
        repository: Optional[PostalCodeRepository] = None,
        external_repository: Optional[IndiaPostRepository] = None,
    ):
        if repository is None:
            csv_path = RESOURCES_DIR / "csv" / "country-pin-code.csv"
            lgd_path = RESOURCES_DIR / "json" / "india-postal-by-pincode.json"
            if not lgd_path.exists():
                lgd_path = PROJECT_ROOT.parent / "india-postal-pincode-dataset" / "json" / "india-postal-by-pincode.json"
            repository = PostalCodeRepository(
                csv_path=csv_path,
                db_path=csv_path.parent / "country-pin-code.sqlite",
                lgd_path=lgd_path,
            )
        self.repository = repository
        self.external_repository = external_repository or IndiaPostRepository(settings.EXTERNAL_BASE_URL)

    async def close(self) -> None:
        await self.external_repository.close()

    def _extract_lgd_metadata(self, pincode: str) -> dict:
        lgd_record = self.repository.get_lgd_record(pincode)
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
        rows = self.repository.get_post_offices(pincode)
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
        result_item = await self.external_repository.fetch_pincode(pincode)
        if result_item is None:
            return None

        formatted_offices: List[Dict] = []
        primary_district = None
        primary_state = None
        primary_country = "India"

        for po in result_item.get("PostOffice") or []:
            district = format_name(po.get("District"))
            state = format_name(po.get("State"))
            country = (po.get("Country") or "India").strip()

            if not primary_district and district:
                primary_district = district
            if not primary_state and state:
                primary_state = state
            if country:
                primary_country = country

            formatted_offices.append({
                "name": (po.get("Name") or "").strip(),
                "branch_type": po.get("BranchType"),
                "delivery_status": po.get("DeliveryStatus"),
                "circle": format_name(po.get("Circle")),
                "district": district,
                "division": format_name(po.get("Division")),
                "region": format_name(po.get("Region")),
                "block": format_name(po.get("Block")),
                "state": state,
                "country": country,
                "pincode": po.get("Pincode"),
                "latitude": None,
                "longitude": None,
            })

        return {
            "pincode": pincode,
            "state": primary_state,
            "district": primary_district,
            "country": primary_country,
            "block": None,
            "blocks": None,
            "state_lgd": None,
            "district_lgd": None,
            "districts": None,
            "total_offices": len(formatted_offices),
            "post_offices": formatted_offices,
            "message": result_item.get("Message", ""),
            "source": "external",
        }

    async def get_pincode_details(self, pincode: str, source: str = "internal") -> Optional[dict]:
        normalized_source = source.strip().lower()
        if normalized_source == "external":
            return await self.get_external_details(pincode)
        elif normalized_source == "internal":
            return self.get_internal_details(pincode)
        else:
            raise ValueError(f"Invalid source '{source}'. Expected 'internal' or 'external'.")


postal_code_service = PostalCodeService()
