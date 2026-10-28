POST_OFFICES_TABLE = "post_offices"

POST_OFFICE_COLUMNS = (
    "pincode",
    "officename",
    "officetype",
    "delivery",
    "district",
    "statename",
    "divisionname",
    "regionname",
    "circlename",
    "latitude",
    "longitude",
)

CREATE_POST_OFFICES_TABLE = f"""
    CREATE TABLE IF NOT EXISTS {POST_OFFICES_TABLE} (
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

CREATE_PINCODE_INDEX = f"CREATE INDEX IF NOT EXISTS idx_pincode ON {POST_OFFICES_TABLE}(pincode);"
