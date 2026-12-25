import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "catalog-sync" / "output" / "storefront-approval.json"
OUTPUT = ROOT / "catalog-data.js"
ARCHIVE = ROOT / "data" / "product-route-archive.json"


def catalog_ids(products):
    return {p["id"] for p in products if isinstance(p.get("id"), str) and p["id"] and p.get("name")}


def updated_route_archive(previous, incoming, archived):
    if not isinstance(archived, list) or any(not isinstance(item, str) or not item.strip() for item in archived):
        raise ValueError("Invalid archived product IDs")
    # Never reintroduce removed products into the public offer or feeds.
    # If a product returns, the active page supersedes its archive page.
    return sorted((set(archived) | catalog_ids(previous)) - catalog_ids(incoming))


def main():
    products = json.loads(SOURCE.read_text(encoding="utf-8"))
    previous = []
    if OUTPUT.exists():
        raw = OUTPUT.read_text(encoding="utf-8")
        match = re.fullmatch(r"\s*window\.ALTCAM_CATALOG\s*=\s*([\s\S]*?)\s*;?\s*", raw)
        if not match:
            raise ValueError("Unexpected previous catalog format")
        previous = json.loads(match.group(1))
    archived = json.loads(ARCHIVE.read_text(encoding="utf-8")) if ARCHIVE.exists() else []
    archive = updated_route_archive(previous, products, archived)
    ARCHIVE.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    payload = "window.ALTCAM_CATALOG = " + json.dumps(products, ensure_ascii=False, indent=2) + ";\n"
    OUTPUT.write_text(payload, encoding="utf-8")
    print(f"Created {OUTPUT.name}: {len(products)} products; {len(archive)} archived routes")


if __name__ == "__main__":
    main()
