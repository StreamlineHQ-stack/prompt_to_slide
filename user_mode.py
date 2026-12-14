from __future__ import annotations

from slide_spec import PlacementPreset, SlideSpec, split_prompt_into_chunks


def generate_user_specs(
    prompt: str,
    slide_count: int,
    bg_color: str = "#111827",
    text_color: str = "#F9FAFB",
    accent_color: str = "#F59E0B",
    placement: PlacementPreset = "center_stack",
    motion_effect: str = "none",
    bg_image_path: str = "",
    fg_image_path: str = "",
) -> list[SlideSpec]:
    chunks = split_prompt_into_chunks(prompt, slide_count)
    specs: list[SlideSpec] = []

    for idx, (headline, body) in enumerate(chunks, start=1):
        specs.append(
            SlideSpec(
                slide_number=idx,
                headline=headline,
                body=body,
                highlight_phrase="",
                bg_color=bg_color,
                text_color=text_color,
                accent_color=accent_color,
                bg_image_path=bg_image_path,
                fg_image_path=fg_image_path,
                placement=placement,
                motion_effect=motion_effect,
                advisory_notes=[],
            )
        )
    return specs