from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from PIL import Image
import requests


def _cache_file(query: str, orientation: str, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{query.strip().lower()}|{orientation}".encode("utf-8")).hexdigest()[:16]
    return cache_dir / f"unsplash_{digest}.jpg"


def _orientation_for_aspect(aspect_ratio: str) -> str:
    if aspect_ratio in ("3:4", "9:16"):
        return "portrait"
    if aspect_ratio == "16:9":
        return "landscape"
    return "squarish"


def fetch_unsplash_photo(
    query: str,
    aspect_ratio: str = "3:4",
    access_key: str | None = None,
    cache_dir: str = "",
) -> tuple[str, dict[str, Any]]:
    """
    Searches Unsplash for a photo matching `query`, caches it locally, and returns (local_path, attribution).
    Raises RuntimeError if no key or no photo is available so caller can fall back cleanly.
    """
    clean_q = (query or "").strip()
    if not clean_q:
        raise ValueError("Unsplash search query cannot be empty")

    key = (access_key or os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()
    if not key:
        raise RuntimeError("UNSPLASH_ACCESS_KEY not set")

    base_cache = Path(cache_dir) if cache_dir else Path(os.getenv("TEMP", "/tmp")) / "apexmorph_unsplash_cache"
    cached = _cache_file(clean_q, aspect_ratio, base_cache)
    meta_path = cached.with_suffix(".json")

    if cached.exists():
        import json

        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"query": clean_q, "source": "unsplash_cache"}
        return str(cached), meta

    orientation = _orientation_for_aspect(aspect_ratio)
    resp = requests.get(
        "https://api.unsplash.com/search/photos",
        params={"query": clean_q, "per_page": 1, "orientation": orientation},
        headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
        timeout=20,
    )
    resp.raise_for_status()
    results = resp.json().get("results") or []
    if not results:
        raise RuntimeError(f"No Unsplash results for query: {clean_q}")

    photo = results[0]
    urls = photo.get("urls") or {}
    img_url = urls.get("regular") or urls.get("full") or urls.get("small")
    if not img_url:
        raise RuntimeError("Unsplash result missing image URL")

    img_resp = requests.get(img_url, timeout=30)
    img_resp.raise_for_status()

    from io import BytesIO

    img = Image.open(BytesIO(img_resp.content)).convert("RGB")
    img.save(cached, format="JPEG", quality=90)

    user_info = photo.get("user") or {}
    attribution = {
        "source": "unsplash",
        "query": clean_q,
        "photo_id": photo.get("id", ""),
        "photographer": user_info.get("name", ""),
        "photographer_username": user_info.get("username", ""),
        "photo_page": (photo.get("links") or {}).get("html", ""),
    }

    import json

    meta_path.write_text(json.dumps(attribution, indent=2), encoding="utf-8")
    return str(cached), attribution