from __future__ import annotations

import re
from typing import Literal

from slide_spec import PlacementPreset, SlideSpec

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


def _split_prompt_into_chunks(prompt: str, slide_count: int) -> list[tuple[str, str]]:
    cleaned = prompt.strip()
    if not cleaned:
        return [
            (f"Slide {i + 1} Headline", "Add your core point or takeaway here.")
            for i in range(max(1, slide_count))
        ]

    # Split on double newlines, semicolons, or sentence boundaries
    raw_parts = [
        p.strip(" -\t\r\n")
        for p in re.split(r"\n\s*\n|;+|\.\s+(?=[A-Z])", cleaned)
        if p.strip(" -\t\r\n")
    ]
    if not raw_parts:
        raw_parts = [cleaned]

    chunks: list[tuple[str, str]] = []
    for idx in range(max(1, slide_count)):
        part = raw_parts[idx % len(raw_parts)]
        words = part.split()
        if len(words) <= 6:
            headline = part
            body = part
        else:
            headline = " ".join(words[:6])
            body = part
        chunks.append((headline, body))
    return chunks


def _pick_highlight_phrase(text: str) -> str:
    words = [w.strip(".,!?:;\"'()[]{}") for w in text.split()]
    meaningful = [w for w in words if len(w) >= 5]
    if not meaningful:
        return ""
    meaningful.sort(key=len, reverse=True)
    return meaningful[0]


def build_deck_specs(
    prompt: str,
    slide_count: int,
    recommendations_enabled: bool,
    goal_effect: GoalEffect = "persuasion",
    user_bg_color: str = "#111827",
    user_text_color: str = "#F9FAFB",
    user_accent_color: str = "#F59E0B",
    user_placement: PlacementPreset = "center_stack",
    user_motion_effect: str = "none",
    bg_image_path: str = "",
    fg_image_path: str = "",
) -> list[SlideSpec]:
    chunks = _split_prompt_into_chunks(prompt, slide_count)
    preset = EFFECT_PRESETS.get(goal_effect, EFFECT_PRESETS["persuasion"])

    specs: list[SlideSpec] = []
    for idx, (headline, body) in enumerate(chunks, start=1):
        if recommendations_enabled:
            has_fg = bool(fg_image_path)
            if has_fg and preset["placement"] == "center_stack":
                recommended_placement: PlacementPreset = "image_left_text_right"
            elif not has_fg and preset["placement"] in ("image_left_text_right", "image_right_text_left"):
                recommended_placement = "center_stack"
            else:
                recommended_placement = preset["placement"]  # type: ignore[assignment]

            highlight = _pick_highlight_phrase(f"{headline} {body}")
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
        else:
            # User mode: strictly honor user selections and neutral defaults; no suggestions
            specs.append(
                SlideSpec(
                    slide_number=idx,
                    headline=headline,
                    body=body,
                    highlight_phrase="",
                    bg_color=user_bg_color,
                    text_color=user_text_color,
                    accent_color=user_accent_color,
                    bg_image_path=bg_image_path,
                    fg_image_path=fg_image_path,
                    placement=user_placement,
                    motion_effect=user_motion_effect,
                    advisory_notes=[],
                )
            )

    return specs