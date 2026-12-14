from __future__ import annotations

import json
from pathlib import Path
import tempfile

import streamlit as st

from recommendations_mode import EFFECT_PRESETS, GoalEffect, generate_recommended_specs
from slide_spec import PlacementPreset, SlideSpec, render_slide_pil, slide_to_png_bytes
from user_mode import generate_user_specs

PLACEMENT_OPTIONS: list[PlacementPreset] = [
    "center_stack",
    "image_left_text_right",
    "image_right_text_left",
    "top_image_bottom_text",
]

MOTION_OPTIONS: list[str] = [
    "none",
    "smooth_fade_up",
    "kinetic_pop",
    "stagger_reveal",
    "hard_cut_zoom",
]


def _save_upload_to_temp(uploaded_file: st.runtime.uploaded_file_manager.UploadedFile | None) -> str:
    if uploaded_file is None:
        return ""
    temp_dir = Path(tempfile.gettempdir()) / "carousel_wizard_uploads"
    temp_dir.mkdir(parents=True, exist_ok=True)
    target = temp_dir / uploaded_file.name
    target.write_bytes(uploaded_file.getvalue())
    return str(target)


def main() -> None:
    st.set_page_config(page_title="Prompt-to-Slide Tool (Pillow)", layout="wide")
    st.title("Prompt-to-Slide Generator")
    st.caption("Dedicated Recommendations Mode and User Mode modules wired to Pillow rendering.")

    if "deck_specs" not in st.session_state:
        st.session_state.deck_specs = []

    with st.sidebar:
        st.header("Mode & Controls")
        recommendations_enabled = st.toggle(
            "Recommendations Mode",
            value=True,
            help="ON: uses recommendations_mode.py. OFF: uses user_mode.py strictly.",
        )
        slide_count = st.slider("Number of Slides", min_value=1, max_value=10, value=4)

        st.divider()
        st.subheader("Media Uploads (Optional)")
        bg_upload = st.file_uploader("Background Image", type=["png", "jpg", "jpeg", "webp"])
        fg_upload = st.file_uploader("Foreground Image / Asset", type=["png", "jpg", "jpeg", "webp"])

        st.divider()
        if recommendations_enabled:
            st.subheader("Recommendations Mode Controls")
            selected_goal: GoalEffect = st.selectbox(
                "Target Effect",
                options=list(EFFECT_PRESETS.keys()),
                format_func=lambda k: EFFECT_PRESETS[k]["label"],
            )  # type: ignore[assignment]
            st.info(EFFECT_PRESETS[selected_goal]["advice"])
            user_bg = "#111827"
            user_text = "#F9FAFB"
            user_accent = "#F59E0B"
            user_placement: PlacementPreset = "center_stack"
            user_motion = "none"
        else:
            st.subheader("User Mode Controls")
            selected_goal = "persuasion"
            user_bg = st.color_picker("Background Color", value="#111827")
            user_text = st.color_picker("Text Color", value="#F9FAFB")
            user_accent = st.color_picker("Accent Color", value="#F59E0B")
            user_placement = st.selectbox("Content & Image Placement", options=PLACEMENT_OPTIONS)  # type: ignore[assignment]
            user_motion = st.selectbox("Motion Tag (for export)", options=MOTION_OPTIONS)

    prompt = st.text_area(
        "Describe your carousel slides or paste raw copy",
        height=140,
        placeholder="Example: Why most coaches lose leads in DMs. Reply fast with a clear next step. Show a simple 3-step booking flow. End with a low-friction call to action.",
    )

    if st.button("Generate Slide Deck", type="primary"):
        bg_path = _save_upload_to_temp(bg_upload)
        fg_path = _save_upload_to_temp(fg_upload)

        if recommendations_enabled:
            st.session_state.deck_specs = generate_recommended_specs(
                prompt=prompt,
                slide_count=slide_count,
                goal_effect=selected_goal,
                bg_image_path=bg_path,
                fg_image_path=fg_path,
            )
        else:
            st.session_state.deck_specs = generate_user_specs(
                prompt=prompt,
                slide_count=slide_count,
                bg_color=user_bg,
                text_color=user_text,
                accent_color=user_accent,
                placement=user_placement,
                motion_effect=user_motion,
                bg_image_path=bg_path,
                fg_image_path=fg_path,
            )

    deck: list[SlideSpec] = st.session_state.deck_specs
    if not deck:
        st.write("Enter a prompt and click **Generate Slide Deck** to build your slides.")
        return

    st.divider()
    st.subheader("Slide Editor & Pillow Preview")

    for idx, spec in enumerate(deck):
        with st.expander(f"Slide {spec.slide_number}: {spec.headline}", expanded=(idx == 0)):
            col_form, col_preview = st.columns([1.15, 0.85])

            with col_form:
                spec.headline = st.text_input("Headline", value=spec.headline, key=f"hl_{idx}")
                spec.body = st.text_area("Body Copy", value=spec.body, height=90, key=f"bd_{idx}")

                c1, c2, c3 = st.columns(3)
                with c1:
                    spec.bg_color = st.color_picker("BG Color", value=spec.bg_color, key=f"bg_{idx}")
                with c2:
                    spec.text_color = st.color_picker("Text Color", value=spec.text_color, key=f"tx_{idx}")
                with c3:
                    spec.accent_color = st.color_picker("Accent Color", value=spec.accent_color, key=f"ac_{idx}")

                c4, c5 = st.columns(2)
                with c4:
                    p_index = PLACEMENT_OPTIONS.index(spec.placement) if spec.placement in PLACEMENT_OPTIONS else 0
                    spec.placement = st.selectbox(
                        "Placement",
                        options=PLACEMENT_OPTIONS,
                        index=p_index,
                        key=f"pl_{idx}",
                    )  # type: ignore[assignment]
                with c5:
                    spec.highlight_phrase = st.text_input(
                        "Highlight Phrase",
                        value=spec.highlight_phrase,
                        key=f"hp_{idx}",
                    )

                if recommendations_enabled and spec.advisory_notes:
                    st.caption("Recommendations applied:")
                    for note in spec.advisory_notes:
                        st.markdown(f"- {note}")

            with col_preview:
                rendered_img = render_slide_pil(spec)
                st.image(
                    slide_to_png_bytes(rendered_img),
                    caption=f"Slide {spec.slide_number} ({spec.placement})",
                    use_container_width=True,
                )

    st.divider()
    st.subheader("Export Deck Spec JSON (for Carousel Engine & Junior Agent)")
    exported_payload = [s.to_dict() for s in deck]
    st.code(json.dumps(exported_payload, indent=2), language="json")


if __name__ == "__main__":
    main()