import asyncio
import sys
import time
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from src.server import app
from src.services.postal_code_service import postal_code_service


async def run_tests():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # TEST 1: Default source (internal) for PIN 752002
        print("=== TEST 1: PIN 752002 with default source (internal) ===")
        t0 = time.perf_counter()
        r1 = await client.get("/api/v1/postal-code/752002")
        t1 = time.perf_counter()
        d1 = r1.json()
        print(f"Status: {r1.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Source: {d1['source']}, District: {d1['district']}, State: {d1['state']}, Block: {d1['block']}")
        assert r1.status_code == 200
        assert d1["source"] == "internal"
        assert d1["district"] == "Puri"
        assert d1["state"] == "Odisha"

        # TEST 2: Explicit source=internal for PIN 560001
        print("\n=== TEST 2: PIN 560001 with explicit ?source=internal ===")
        t0 = time.perf_counter()
        r2 = await client.get("/api/v1/postal-code/560001?source=internal")
        t1 = time.perf_counter()
        d2 = r2.json()
        print(f"Status: {r2.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Source: {d2['source']}, District: {d2['district']}, State: {d2['state']}")
        assert r2.status_code == 200
        assert d2["source"] == "internal"
        assert d2["state"] == "Karnataka"

        # TEST 2B: Internal rich branch details for PIN 534201
        print("\n=== TEST 2B: PIN 534201 with rich internal branch offices ===")
        t0 = time.perf_counter()
        r2b = await client.get("/api/v1/postal-code/534201?source=internal")
        t1 = time.perf_counter()
        d2b = r2b.json()
        print(f"Status: {r2b.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Offices: {d2b['total_offices']}, First branch: {d2b['post_offices'][0]['name']}")
        assert r2b.status_code == 200
        assert d2b["source"] == "internal"
        assert d2b["total_offices"] == 3
        assert d2b["post_offices"][0]["latitude"] is not None

        # TEST 3: Explicit source=external for PIN 752002
        print("\n=== TEST 3: PIN 752002 with explicit ?source=external ===")
        t0 = time.perf_counter()
        r3 = await client.get("/api/v1/postal-code/752002?source=external")
        t1 = time.perf_counter()
        d3 = r3.json()
        print(f"Status: {r3.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Source: {d3['source']}, District: {d3['district']}, State: {d3['state']}")
        print(f"Total Post Offices: {d3['total_offices']}")
        if d3.get("post_offices"):
            print(f"First Post Office Branch: {d3['post_offices'][0]}")
        assert r3.status_code == 200
        assert d3["source"] == "external"
        assert d3["district"] == "Puri"
        assert d3["total_offices"] > 0
        assert len(d3["post_offices"]) > 0

        # TEST 4: Invalid source parameter
        print("\n=== TEST 4: Invalid source param ?source=unknown ===")
        t0 = time.perf_counter()
        r4 = await client.get("/api/v1/postal-code/752002?source=unknown")
        t1 = time.perf_counter()
        print(f"Status: {r4.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Detail: {r4.json()['detail']}")
        assert r4.status_code == 400

        # TEST 5: Invalid PIN format
        print("\n=== TEST 5: Invalid PIN format '123' ===")
        t0 = time.perf_counter()
        r5 = await client.get("/api/v1/postal-code/123")
        t1 = time.perf_counter()
        print(f"Status: {r5.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Detail: {r5.json()['detail']}")
        assert r5.status_code == 400

        # TEST 6: Nonexistent PIN on internal source
        print("\n=== TEST 6: Nonexistent PIN '000000' on internal source ===")
        t0 = time.perf_counter()
        r6 = await client.get("/api/v1/postal-code/000000?source=internal")
        t1 = time.perf_counter()
        print(f"Status: {r6.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Detail: {r6.json()['detail']}")
        assert r6.status_code == 404

        # TEST 7: Nonexistent PIN on external source
        print("\n=== TEST 7: Nonexistent PIN '000000' on external source ===")
        t0 = time.perf_counter()
        r7 = await client.get("/api/v1/postal-code/000000?source=external")
        t1 = time.perf_counter()
        print(f"Status: {r7.status_code} (took {(t1 - t0) * 1000:.3f} ms)")
        print(f"Detail: {r7.json()['detail']}")
        assert r7.status_code == 404

    await postal_code_service.close()
    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")


if __name__ == "__main__":
    asyncio.run(run_tests())
