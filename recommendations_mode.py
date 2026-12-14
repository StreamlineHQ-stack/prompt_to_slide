from __future__ import annotations

from typing import Literal

from slide_spec import PlacementPreset, SlideSpec, split_prompt_into_chunks

GoalEffect = Literal["authority", "persuasion", "education", "bold_contrast"]

EFFECT_PRESETS: dict[GoalEffect, dict[str, str]] = {
    "authority": {
        "label": "Authority & Trust",
        "bg_color": "#0F172A",
        "text_color": "#F8FAFC",
        "accent_color": "#F59E0B",
        "placement": "image_left_text_right",
        "motion_effect": "smooth_fade_up",
        "advice": (
            "Deep navy with warm amber builds credibility and keeps visual noise low. "
            "Side-by-side placement separates supporting visuals from core claims."
        ),
    },
    "persuasion": {
        "label": "Urgency & Persuasion",
        "bg_color": "#111827",
        "text_color": "#F9FAFB",
        "accent_color": "#F43F5E",
        "placement": "center_stack",
        "motion_effect": "kinetic_pop",
        "advice": (
            "High-contrast dark canvas with a vivid coral accent draws eyes to key outcomes. "
            "Centered stacking focuses attention on the hook and callout phrase."
        ),
    },
    "education": {
        "label": "Clarity & Education",
        "bg_color": "#FAF9F6",
        "text_color": "#1E293B",
        "accent_color": "#2563EB",
        "placement": "top_image_bottom_text",
        "motion_effect": "stagger_reveal",
        "advice": (
            "Soft off-white with crisp slate text reduces reading fatigue on instructional slides. "
            "Top-to-bottom flow supports step-by-step scanning."
        ),
    },
    "bold_contrast": {
        "label": "Bold Disruption",
        "bg_color": "#000000",
        "text_color": "#FFFFFF",
        "accent_color": "#A3E635",
        "placement": "image_right_text_left",
        "motion_effect": "hard_cut_zoom",
        "advice": (
            "Pure black and high-energy lime create strong pattern interruption on social feeds. "
            "Right-side visuals balance punchy left-aligned statements."
        ),
    },
}


def _suggest_highlight_phrase(text: str) -> str:
    words = [w.strip(".,!?:;\"'()[]{}") for w in text.split()]
    meaningful = [w for w in words if len(w) >= 5]
    if not meaningful:
        return ""
    meaningful.sort(key=len, reverse=True)
    return meaningful[0]


def generate_recommended_specs(
    prompt: str,
    slide_count: int,
    goal_effect: GoalEffect = "persuasion",
    bg_image_path: str = "",
    fg_image_path: str = "",
) -> list[SlideSpec]:
    chunks = split_prompt_into_chunks(prompt, slide_count)
    preset = EFFECT_PRESETS.get(goal_effect, EFFECT_PRESETS["persuasion"])
    has_fg = bool(fg_image_path)

    specs: list[SlideSpec] = []
    for idx, (headline, body) in enumerate(chunks, start=1):
        if has_fg and preset["placement"] == "center_stack":
            recommended_placement: PlacementPreset = "image_left_text_right"
        elif not has_fg and preset["placement"] in ("image_left_text_right", "image_right_text_left"):
            recommended_placement = "center_stack"
        else:
            recommended_placement = preset["placement"]  # type: ignore[assignment]

        highlight = _suggest_highlight_phrase(f"{headline} {body}")
        notes = [preset["advice"]]
        if highlight:
            notes.append(f"Suggested emphasis on '{highlight}' to anchor key meaning.")
        notes.append(f"Suggested motion preset: {preset['motion_effect']}.")

        specs.append(
            SlideSpec(
                slide_number=idx,
                headline=headline,
                body=body,
                highlight_phrase=highlight,
                bg_color=preset["bg_color"],
                text_color=preset["text_color"],
                accent_color=preset["accent_color"],
                bg_image_path=bg_image_path,
                fg_image_path=fg_image_path,
                placement=recommended_placement,
                motion_effect=preset["motion_effect"],
                advisory_notes=notes,
            )
        )
    return specs