"""Download the regulation PDFs listed in data/sources.yaml into data/raw/."""

from pathlib import Path
import time

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "data" / "sources.yaml"
RAW_DIR = ROOT / "data" / "raw"
HEADERS = {"User-Agent": "Mozilla/5.0 (hr-copilot research project)"}


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    docs = yaml.safe_load(SOURCES.read_text(encoding="utf-8"))["documents"]
    for doc in docs:
        target = RAW_DIR / f"{doc['id']}.pdf"
        if target.exists() and target.stat().st_size > 0:
            print(f"skip   {doc['id']} (already downloaded)")
            continue
        resp = requests.get(doc["pdf_url"], headers=HEADERS, timeout=120)
        resp.raise_for_status()
        if not resp.content.startswith(b"%PDF"):
            raise RuntimeError(f"{doc['id']}: response is not a PDF")
        target.write_bytes(resp.content)
        print(f"saved  {doc['id']} ({len(resp.content) / 1024:.0f} KB)")
        time.sleep(1)  # be polite to the JDIH server


if __name__ == "__main__":
    main()
