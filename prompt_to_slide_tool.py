from __future__ import annotations

from pathlib import Path
import tempfile

from PIL import Image
import streamlit as st

from nano_banana_backdrop import generate_slide_backdrop
from slide_spec import PlacementPreset, _fit_and_paste, _hex_to_rgb, slide_to_png_bytes

PLACEMENT_OPTIONS: list[PlacementPreset] = [
    "center_stack",
    "image_left_text_right",
    "image_right_text_left",
    "top_image_bottom_text",
]


def _save_upload_to_temp(uploaded_file: st.runtime.uploaded_file_manager.UploadedFile | None) -> str:
    if uploaded_file is None:
        return ""
    temp_dir = Path(tempfile.gettempdir()) / "carousel_wizard_uploads"
    temp_dir.mkdir(parents=True, exist_ok=True)
    target = temp_dir / uploaded_file.name
    target.write_bytes(uploaded_file.getvalue())
    return str(target)


def _render_visual_only_slide(
    slide_number: int,
    bg_color: str = "#111827",
    accent_color: str = "#F59E0B",
    bg_image_path: str = "",
    fg_image_path: str = "",
    placement: PlacementPreset = "center_stack",
    width: int = 1080,
    height: int = 1350,
) -> Image.Image:
    """Renders the text-free visual slide/backdrop base for inspection prior to content insertion."""
    bg_rgb = _hex_to_rgb(bg_color, (17, 24, 39))
    canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))

    if bg_image_path:
        _fit_and_paste(canvas, bg_image_path, (0, 0, width, height), cover=True)

    pad = 80
    content_top = 140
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

    return canvas.convert("RGB")


def main() -> None:
    st.set_page_config(page_title="Prompt-to-Slide: Step 1 Visuals", layout="wide")
    st.title("Prompt-to-Slide — Step 1: Visual Slide & Backdrop")
    st.caption("Build and inspect clean visual bases first before content generation or placement.")

    if "visual_slides" not in st.session_state:
        st.session_state.visual_slides = []
    if "visual_gen_id" not in st.session_state:
        st.session_state.visual_gen_id = 0
    if "visuals_approved" not in st.session_state:
        st.session_state.visuals_approved = False

    with st.sidebar:
        st.header("Visual Base Controls")
        slide_count = st.slider("Number of Slides", min_value=1, max_value=10, value=4)
        visual_source = st.selectbox(
            "Backdrop Source",
            options=["Nano Banana Scene", "Solid Color", "Uploaded Background"],
            index=0,
        )
        aspect_ratio = st.selectbox("Aspect Ratio", options=["3:4", "1:1", "9:16", "16:9"], index=0)
        default_bg = st.color_picker("Base / Fallback Color", value="#0F172A")
        default_accent = st.color_picker("Accent Color", value="#F59E0B")
        default_placement = st.selectbox("Visual Zone Preset", options=PLACEMENT_OPTIONS, index=0)

        st.divider()
        st.subheader("Optional Image Files")
        bg_upload = st.file_uploader("Background Image", type=["png", "jpg", "jpeg", "webp"])
        fg_upload = st.file_uploader("Foreground Asset", type=["png", "jpg", "jpeg", "webp"])

    scene_prompt = st.text_input(
        "Custom Scene Prompt (for Nano Banana)",
        value="a dark sky with twinkling stars",
        placeholder="Example: a dark sky with twinkling stars, deep midnight blue and purple",
        disabled=(visual_source != "Nano Banana Scene"),
    )

    if st.button("Generate Visual Slides", type="primary"):
        st.session_state.visual_gen_id += 1
        st.session_state.visuals_approved = False

        uploaded_bg_path = _save_upload_to_temp(bg_upload)
        fg_path = _save_upload_to_temp(fg_upload)

        nb_bg_path = ""
        nb_source = "none"
        if visual_source == "Nano Banana Scene" and scene_prompt.strip():
            nb_bg_path, nb_source = generate_slide_backdrop(
                scene_description=scene_prompt.strip(),
                aspect_ratio=aspect_ratio,
                allow_local_fallback=True,
            )

        active_bg_path = (
            uploaded_bg_path
            if visual_source == "Uploaded Background"
            else (nb_bg_path if visual_source == "Nano Banana Scene" else "")
        )

        slides = []
        for idx in range(1, slide_count + 1):
            slides.append(
                {
                    "slide_number": idx,
                    "visual_source": visual_source,
                    "backdrop_source_used": nb_source if visual_source == "Nano Banana Scene" else visual_source.lower(),
                    "scene_prompt": scene_prompt.strip() if visual_source == "Nano Banana Scene" else "",
                    "aspect_ratio": aspect_ratio,
                    "bg_color": default_bg,
                    "accent_color": default_accent,
                    "bg_image_path": active_bg_path,
                    "fg_image_path": fg_path,
                    "placement": default_placement,
                }
            )
        st.session_state.visual_slides = slides

    slides = st.session_state.visual_slides
    if not slides:
        st.info("Configure your backdrop or scene prompt and click **Generate Visual Slides** to inspect the visual layer.")
        return

    gen_id = st.session_state.visual_gen_id
    st.divider()
    st.subheader("Step 1 Visual Preview (Text-Free)")

    for i, item in enumerate(slides):
        with st.expander(f"Slide {item['slide_number']} Visual ({item['backdrop_source_used']})", expanded=(i == 0)):
            col_ctrl, col_img = st.columns([1.1, 0.9])
            with col_ctrl:
                item["bg_color"] = st.color_picker("BG Color", value=item["bg_color"], key=f"v_bg_{gen_id}_{i}")
                item["accent_color"] = st.color_picker("Accent Color", value=item["accent_color"], key=f"v_ac_{gen_id}_{i}")
                p_idx = PLACEMENT_OPTIONS.index(item["placement"]) if item["placement"] in PLACEMENT_OPTIONS else 0
                item["placement"] = st.selectbox(
                    "Visual Zone",
                    options=PLACEMENT_OPTIONS,
                    index=p_idx,
                    key=f"v_pl_{gen_id}_{i}",
                )
                if item["bg_image_path"]:
                    st.caption(f"Backdrop path: `{item['bg_image_path']}`")
            with col_img:
                vis_img = _render_visual_only_slide(
                    slide_number=item["slide_number"],
                    bg_color=item["bg_color"],
                    accent_color=item["accent_color"],
                    bg_image_path=item["bg_image_path"],
                    fg_image_path=item["fg_image_path"],
                    placement=item["placement"],
                )
                st.image(slide_to_png_bytes(vis_img), caption=f"Slide {item['slide_number']} Visual Base", use_container_width=True)

    st.divider()
    if st.button("Approve Visual Bases for Content Step"):
        st.session_state.visuals_approved = True
        st.success("Visual bases approved and stored in `st.session_state.visual_slides`—ready for content generation & placement next.")


if __name__ == "__main__":
    main()