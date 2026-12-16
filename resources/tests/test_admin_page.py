"""The staff admin page, served by this server at /admin (built with `cd frontend && npm run build:admin`).

    python resources/tests/test_admin_page.py
"""
import asyncio
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")

import httpx
from src.app import ADMIN_PAGE, create_app

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"


async def main() -> None:
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        page = await c.get("/admin/")
        assert page.status_code == 200 and "text/html" in page.headers["content-type"], page.status_code
        files = re.findall(r'(?:src|href)="(/admin/[^"]+)"', page.text)
        assert files and all(f.startswith("/admin/") for f in files), files
        for f in files:  # every file the page asks for is there
            r = await c.get(f)
            assert r.status_code == 200 and r.content, (f, r.status_code)
        assert (await c.get("/admin", follow_redirects=False)).status_code in (307, 308)
        assert (await c.get("/admin/nothing.js")).status_code == 404
    # The built page is not older than the code it was built from.
    built = max(p.stat().st_mtime for p in ADMIN_PAGE.rglob("*") if p.is_file())
    newest = max(p.stat().st_mtime for p in FRONTEND.rglob("*") if p.is_file())
    assert built >= newest - 1, "frontend/ changed after the admin page was built: run `cd frontend && npm run build:admin`"
    print("OK    /admin serves the built page and every file it asks for; it is up to date")
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(main())
