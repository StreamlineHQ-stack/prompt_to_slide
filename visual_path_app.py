from __future__ import annotations

import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from PIL import Image, ImageDraw
import requests
import streamlit as st

from nano_banana_backdrop import generate_slide_backdrop
from slide_spec import PlacementPreset, _fit_and_paste, _hex_to_rgb, slide_to_png_bytes

PLACEMENT_OPTIONS: list[PlacementPreset] = [
    "center_stack",
    "image_left_text_right",
    "image_right_text_left",
    "top_image_bottom_text",
]

ASPECT_OPTIONS: list[str] = ["3:4", "1:1", "9:16", "16:9"]
UTM_SOURCE = "ApexMorph_SIA"
UTM_MEDIUM = "referral"


def _with_utm_params(raw_url: str, utm_source: str = UTM_SOURCE, utm_medium: str = UTM_MEDIUM) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    query_pairs = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query_pairs["utm_source"] = utm_source
    query_pairs["utm_medium"] = utm_medium
    new_query = urlencode(query_pairs)
    return urlunparse(parsed._replace(query=new_query))


def _trigger_unsplash_download(download_location: str, access_key: str) -> bool:
    """Pings Unsplash's photo.links.download_location endpoint with client_id authorization."""
    dl_url = (download_location or "").strip()
    if not dl_url or not access_key:
        return False
    parsed = urlparse(dl_url)
    query_pairs = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "client_id" not in query_pairs:
        query_pairs["client_id"] = access_key
    authed_url = urlunparse(parsed._replace(query=urlencode(query_pairs)))
    resp = requests.get(authed_url, timeout=15)
    resp.raise_for_status()
    return True


def _unsplash_cache_file(query: str, orientation: str, cache_dir: Path) -> Path:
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
    trigger_download: bool = True,
) -> tuple[str, dict[str, Any]]:
    """
    Searches Unsplash for a photo matching `query`, pings download_location when selected,
    caches it locally, and returns (local_path, attribution_with_utm_links).
    """
    clean_q = (query or "").strip()
    if not clean_q:
        raise ValueError("Unsplash search query cannot be empty")

    key = (access_key or os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()
    if not key:
        raise RuntimeError("UNSPLASH_ACCESS_KEY not set")

    orientation = _orientation_for_aspect(aspect_ratio)
    base_cache = Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "apexmorph_unsplash_cache"
    cached = _unsplash_cache_file(clean_q, orientation, base_cache)
    meta_path = cached.with_suffix(".json")

    if cached.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if trigger_download and meta.get("download_location"):
            try:
                _trigger_unsplash_download(str(meta["download_location"]), key)
                meta["download_tracked"] = True
                meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            except requests.RequestException:
                meta["download_tracked"] = False
        return str(cached), meta

    resp = requests.get(
        "https://api.unsplash.com/search/photos",
        params={"query": clean_q, "per_page": 1, "orientation": orientation},
        headers={"Authorization": f"Client-ID {key}", "Accept-Version": "v1"},
        timeout=20,
    )
    resp.raise_for_status()
    results = resp.json().get("results") or []
    if not results:
        raise RuntimeError(f"No Unsplash photo found for: {clean_q}")

    photo = results[0]
    urls = photo.get("urls") or {}
    img_url = urls.get("regular") or urls.get("full") or urls.get("small")
    if not img_url:
        raise RuntimeError("Unsplash photo missing image URL")

    links = photo.get("links") or {}
    download_location = (links.get("download_location") or "").strip()
    download_tracked = False
    if trigger_download and download_location:
        try:
            download_tracked = _trigger_unsplash_download(download_location, key)
        except requests.RequestException:
            download_tracked = False

    img_resp = requests.get(img_url, timeout=30)
    img_resp.raise_for_status()

    img = Image.open(BytesIO(img_resp.content)).convert("RGB")
    img.save(cached, format="JPEG", quality=90)

    user_info = photo.get("user") or {}
    photographer_name = user_info.get("name") or "Unsplash Photographer"
    raw_profile_url = (user_info.get("links") or {}).get("html") or (
        f"https://unsplash.com/@{user_info['username']}" if user_info.get("username") else "https://unsplash.com"
    )
    photographer_utm_url = _with_utm_params(raw_profile_url)
    unsplash_utm_url = _with_utm_params("https://unsplash.com")
    photo_page_utm_url = _with_utm_params(links.get("html") or "https://unsplash.com")

    attribution: dict[str, Any] = {
        "source": "unsplash",
        "query": clean_q,
        "photo_id": photo.get("id", ""),
        "image_url": img_url,
        "download_location": download_location,
        "download_tracked": download_tracked,
        "photographer": photographer_name,
        "photographer_username": user_info.get("username", ""),
        "photographer_url": photographer_utm_url,
        "photo_page_url": photo_page_utm_url,
        "unsplash_url": unsplash_utm_url,
        "attribution_text": f"Photo by {photographer_name} on Unsplash",
    }
    meta_path.write_text(json.dumps(attribution, indent=2), encoding="utf-8")
    return str(cached), attribution


def _save_upload_to_temp(uploaded_file: Any) -> str:
    if uploaded_file is None:
        return ""
    temp_dir = Path(tempfile.gettempdir()) / "apexmorph_visual_uploads"
    temp_dir.mkdir(parents=True, exist_ok=True)
    target = temp_dir / uploaded_file.name
    target.write_bytes(uploaded_file.getvalue())
    return str(target)


def _render_visual_base(
    bg_color: str,
    accent_color: str,
    bg_image_path: str,
    fg_image_path: str,
    placement: PlacementPreset,
    width: int = 1080,
    height: int = 1350,
) -> Image.Image:
    """Renders the clean visual canvas + optional foreground asset without extra credit stamps."""
    bg_rgb = _hex_to_rgb(bg_color, (15, 23, 42))
    accent_rgb = _hex_to_rgb(accent_color, (245, 158, 11))
    canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))

    if bg_image_path and Path(bg_image_path).exists():
        _fit_and_paste(canvas, bg_image_path, (0, 0, width, height), cover=True)

    pad = 80
    content_top = 130
    content_bottom = height - 80

    if placement == "image_left_text_right":
        img_box = (pad, content_top + 40, width // 2 - 20, content_bottom - 40)
    elif placement == "image_right_text_left":
        img_box = (width // 2 + 20, content_top + 40, width - pad, content_bottom - 40)
    elif placement == "top_image_bottom_text":
        img_box = (pad, content_top, width - pad, content_top + 420)
    else:
        img_box = (pad + 120, content_top, width - pad - 120, content_top + 360)

    if fg_image_path and Path(fg_image_path).exists():
        _fit_and_paste(canvas, fg_image_path, img_box, cover=False)

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([pad, 64, pad + 68, 74], radius=5, fill=(*accent_rgb, 255))
    return canvas.convert("RGB")


def main() -> None:
    st.set_page_config(page_title="Slide Studio — Visual Path", layout="wide")
    st.title("Prompt-to-Slide: Visual Path")
    st.caption("Generate and inspect visual slides/backdrops first before adding or generating content.")

    if "visual_deck" not in st.session_state:
        st.session_state.visual_deck = []
    if "visual_gen_id" not in st.session_state:
        st.session_state.visual_gen_id = 0
    if "visual_path_approved" not in st.session_state:
        st.session_state.visual_path_approved = False

    with st.sidebar:
        st.header("Visual Controls")
        slide_count = st.slider("Number of Slides", min_value=1, max_value=10, value=4)
        visual_source = st.selectbox(
            "Visual Source",
            options=["Nano Banana Scene", "Unsplash Photo", "Solid Color", "Uploaded Background"],
            index=0,
        )
        aspect_ratio = st.selectbox("Aspect Ratio", options=ASPECT_OPTIONS, index=0)
        base_bg = st.color_picker("Base / Fallback Color", value="#0F172A")
        base_accent = st.color_picker("Accent Color", value="#F59E0B")
        base_placement: PlacementPreset = st.selectbox(
            "Layout Zone",
            options=PLACEMENT_OPTIONS,
            index=0,
        )  # type: ignore[assignment]

        st.divider()
        st.subheader("Optional Media")
        bg_upload = st.file_uploader("Background Image", type=["png", "jpg", "jpeg", "webp"])
        fg_upload = st.file_uploader("Foreground Asset", type=["png", "jpg", "jpeg", "webp"])

    scene_prompt = st.text_input(
        "Scene / Photo Query",
        value="a dark sky with twinkling stars",
        disabled=(visual_source not in ("Nano Banana Scene", "Unsplash Photo")),
        help="Used for Nano Banana scene generation or Unsplash photo search.",
    )

    if st.button("Build Visual Slides", type="primary"):
        st.session_state.visual_gen_id += 1
        st.session_state.visual_path_approved = False

        uploaded_bg_path = _save_upload_to_temp(bg_upload)
        fg_path = _save_upload_to_temp(fg_upload)

        active_bg = ""
        resolved_source = "solid"
        attribution_data: dict[str, Any] = {}
        query_or_scene = scene_prompt.strip() or "a dark sky with twinkling stars"

        if visual_source == "Uploaded Background":
            active_bg = uploaded_bg_path
            resolved_source = "uploaded" if active_bg else "solid"
        elif visual_source == "Unsplash Photo":
            try:
                active_bg, attribution_data = fetch_unsplash_photo(
                    query=query_or_scene,
                    aspect_ratio=aspect_ratio,
                    trigger_download=True,
                )
                resolved_source = "unsplash"
            except Exception as exc:
                st.warning(f"Unsplash unavailable ({exc}); falling back to backdrop generator.")
                active_bg, resolved_source = generate_slide_backdrop(
                    scene_description=query_or_scene,
                    aspect_ratio=aspect_ratio,
                    allow_local_fallback=True,
                )
        elif visual_source == "Nano Banana Scene":
            active_bg, resolved_source = generate_slide_backdrop(
                scene_description=query_or_scene,
                aspect_ratio=aspect_ratio,
                allow_local_fallback=True,
            )

        st.session_state.visual_deck = [
            {
                "slide_number": idx,
                "visual_source": visual_source,
                "backdrop_source": resolved_source,
                "attribution": attribution_data,
                "scene_prompt": query_or_scene if visual_source in ("Nano Banana Scene", "Unsplash Photo") else "",
                "aspect_ratio": aspect_ratio,
                "bg_color": base_bg,
                "accent_color": base_accent,
                "bg_image_path": active_bg,
                "fg_image_path": fg_path,
                "placement": base_placement,
            }
            for idx in range(1, slide_count + 1)
        ]

    deck: list[dict[str, Any]] = st.session_state.visual_deck
    if not deck:
        st.info("Choose your visual source and click **Build Visual Slides** to preview the visual layer.")
        return

    gen_id = st.session_state.visual_gen_id
    st.divider()
    st.subheader("Visual Slide Previews")

    for i, item in enumerate(deck):
        with st.expander(
            f"Slide {item['slide_number']} — {item['visual_source']} ({item['backdrop_source']})",
            expanded=(i == 0),
        ):
            left_col, right_col = st.columns([1.1, 0.9])
            with left_col:
                item["bg_color"] = st.color_picker("BG Color", value=item["bg_color"], key=f"vp_bg_{gen_id}_{i}")
                item["accent_color"] = st.color_picker("Accent Color", value=item["accent_color"], key=f"vp_ac_{gen_id}_{i}")
                p_idx = PLACEMENT_OPTIONS.index(item["placement"]) if item["placement"] in PLACEMENT_OPTIONS else 0
                item["placement"] = st.selectbox(
                    "Layout Zone",
                    options=PLACEMENT_OPTIONS,
                    index=p_idx,
                    key=f"vp_pl_{gen_id}_{i}",
                )  # type: ignore[assignment]

                attr = item.get("attribution") or {}
                if item.get("backdrop_source") == "unsplash" and attr:
                    photographer = attr.get("photographer") or "Unsplash Photographer"
                    p_url = attr.get("photographer_url") or _with_utm_params("https://unsplash.com")
                    u_url = attr.get("unsplash_url") or _with_utm_params("https://unsplash.com")
                    st.markdown(
                        f"Photo by [{photographer}]({p_url}) on [Unsplash]({u_url})"
                    )
                    if attr.get("download_tracked"):
                        st.caption("Download usage tracked via Unsplash API.")

                if item["bg_image_path"]:
                    st.caption(f"Backdrop: `{item['bg_image_path']}`")
            with right_col:
                preview = _render_visual_base(
                    bg_color=item["bg_color"],
                    accent_color=item["accent_color"],
                    bg_image_path=item["bg_image_path"],
                    fg_image_path=item["fg_image_path"],
                    placement=item["placement"],
                )
                st.image(
                    slide_to_png_bytes(preview),
                    caption=f"Slide {item['slide_number']} Visual Base",
                    use_container_width=True,
                )

    st.divider()
    if st.button("Confirm Visuals & Continue to Content"):
        st.session_state.visual_path_approved = True
        st.success("Visual slides confirmed in `st.session_state.visual_deck`. Ready for the content step next.")


if __name__ == "__main__":
    main()