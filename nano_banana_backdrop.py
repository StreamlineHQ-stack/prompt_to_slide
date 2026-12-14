from __future__ import annotations

import base64
import hashlib
from io import BytesIO
import os
from pathlib import Path
import random
from typing import Any

from PIL import Image, ImageDraw
import requests


def _cache_path(prompt: str, aspect_ratio: str, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(f"{prompt.strip()}|{aspect_ratio.strip()}".encode("utf-8")).hexdigest()[:16]
    return cache_dir / f"nb_bg_{digest}.png"


def _build_backdrop_prompt(user_scene: str) -> str:
    cleaned = user_scene.strip()
    return (
        f"{cleaned}. Atmospheric background scene only, clean negative space for text layout, "
        "no text, no letters, no numbers, no logos, no watermarks."
    )


def _aspect_to_pixels(aspect_ratio: str) -> tuple[int, int]:
    mapping = {
        "3:4": (1080, 1350),
        "1:1": (1080, 1080),
        "9:16": (1080, 1920),
        "16:9": (1344, 768),
    }
    return mapping.get(aspect_ratio, (1080, 1350))


def _offline_starfield_fallback(out_path: Path, aspect_ratio: str, seed_text: str) -> str:
    width, height = _aspect_to_pixels(aspect_ratio)
    seed_val = int(hashlib.md5(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_val)

    img = Image.new("RGBA", (width, height), (10, 12, 32, 255))
    draw = ImageDraw.Draw(img)

    # Soft vertical cosmic gradient bands
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(12 * (1 - t) + 34 * t)
        g = int(14 * (1 - t) + 18 * t)
        b = int(42 * (1 - t) + 68 * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b, 255))

    # Twinkling stars
    star_colors = [
        (255, 255, 255, 235),
        (216, 180, 254, 210),
        (147, 197, 253, 210),
        (253, 224, 71, 185),
    ]
    for _ in range(180):
        x = rng.randint(0, width - 1)
        y = rng.randint(0, height - 1)
        radius = rng.choice([1, 1, 2, 3])
        color = rng.choice(star_colors)
        draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color)

    img.convert("RGB").save(out_path, format="PNG")
    return str(out_path)


def _save_image_bytes(raw_bytes: bytes, out_path: Path) -> str:
    img = Image.open(BytesIO(raw_bytes)).convert("RGB")
    img.save(out_path, format="PNG")
    return str(out_path)


def _generate_via_gemini_sdk(
    full_prompt: str,
    aspect_ratio: str,
    model_name: str,
    out_path: Path,
) -> str | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return None

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=full_prompt,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
        ),
    )

    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline = getattr(part, "inline_data", None)
            data = getattr(inline, "data", None)
            if isinstance(data, bytes) and data:
                return _save_image_bytes(data, out_path)
            if isinstance(data, str) and data:
                return _save_image_bytes(base64.b64decode(data), out_path)
    return None


def _generate_via_openrouter(
    full_prompt: str,
    model_name: str,
    out_path: Path,
) -> str | None:
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return None

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": [{"role": "user", "content": full_prompt}],
    }
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers=headers,
        json=payload,
        timeout=45,
    )
    resp.raise_for_status()
    data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        return None
    message = choices[0].get("message") or {}

    # Handle OpenRouter image array or base64 data URI in content
    images = message.get("images") or []
    for item in images:
        url = ((item.get("image_url") or {}).get("url") or "").strip()
        if url.startswith("data:image/") and ";base64," in url:
            b64_part = url.split(";base64,", 1)[1]
            return _save_image_bytes(base64.b64decode(b64_part), out_path)

    content = message.get("content")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "image_url":
                url = ((block.get("image_url") or {}).get("url") or "").strip()
                if url.startswith("data:image/") and ";base64," in url:
                    b64_part = url.split(";base64,", 1)[1]
                    return _save_image_bytes(base64.b64decode(b64_part), out_path)

    return None


def generate_slide_backdrop(
    scene_description: str,
    aspect_ratio: str = "3:4",
    provider: str = "auto",
    gemini_model: str = "gemini-nano-banana-3",
    openrouter_model: str = "google/gemini-3.1-flash-image-preview",
    cache_dir: str = "",
    allow_local_fallback: bool = True,
) -> tuple[str, str]:
    """
    Generates a clean background image (no baked-in text) for Pillow text compositing.
    Returns (image_path, source_used).
    """
    base_cache = Path(cache_dir) if cache_dir else Path(os.getenv("TEMP", "/tmp")) / "carousel_nb_cache"
    cached = _cache_path(scene_description, aspect_ratio, base_cache)
    if cached.exists():
        return str(cached), "cache"

    full_prompt = _build_backdrop_prompt(scene_description)

    if provider in ("auto", "gemini"):
        path = _generate_via_gemini_sdk(full_prompt, aspect_ratio, gemini_model, cached)
        if path:
            return path, f"gemini:{gemini_model}"

    if provider in ("auto", "openrouter"):
        try:
            path = _generate_via_openrouter(full_prompt, openrouter_model, cached)
            if path:
                return path, f"openrouter:{openrouter_model}"
        except requests.RequestException:
            pass

    if allow_local_fallback:
        return _offline_starfield_fallback(cached, aspect_ratio, scene_description), "local_fallback"

    raise RuntimeError("No image backdrop provider succeeded and local fallback is disabled.")