from __future__ import annotations

from dataclasses import asdict, dataclass, field
from io import BytesIO
from pathlib import Path
import re
from typing import Any, Literal

from PIL import Image, ImageDraw, ImageFont

PlacementPreset = Literal[
    "center_stack",
    "image_left_text_right",
    "image_right_text_left",
    "top_image_bottom_text",
]


@dataclass
class SlideSpec:
    slide_number: int
    headline: str
    body: str
    highlight_phrase: str = ""
    bg_color: str = "#111827"
    text_color: str = "#F9FAFB"
    accent_color: str = "#F59E0B"
    bg_image_path: str = ""
    fg_image_path: str = ""
    placement: PlacementPreset = "center_stack"
    font_size_headline: int = 54
    font_size_body: int = 30
    motion_effect: str = "none"
    advisory_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def split_prompt_into_chunks(prompt: str, slide_count: int) -> list[tuple[str, str]]:
    cleaned = prompt.strip()
    if not cleaned:
        return [
            (f"Slide {i + 1} Headline", "Add your core point or takeaway here.")
            for i in range(max(1, slide_count))
        ]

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


def _hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = (17, 24, 39)) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    try:
        return tuple(int(cleaned[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return fallback


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _draw_wrapped_lines(
    draw: ImageDraw.ImageDraw,
    lines: list[str],
    x: int,
    y: int,
    line_height: int,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    default_color: tuple[int, int, int],
    highlight_phrase: str = "",
    highlight_color: tuple[int, int, int] = (245, 158, 11),
) -> int:
    hl_clean = highlight_phrase.strip().lower()
    cursor_y = y
    for line in lines:
        if hl_clean and hl_clean in line.lower():
            start_idx = line.lower().find(hl_clean)
            end_idx = start_idx + len(hl_clean)
            parts = [
                (line[:start_idx], default_color),
                (line[start_idx:end_idx], highlight_color),
                (line[end_idx:], default_color),
            ]
            cursor_x = x
            for segment, color in parts:
                if not segment:
                    continue
                draw.text((cursor_x, cursor_y), segment, font=font, fill=color)
                seg_box = draw.textbbox((cursor_x, cursor_y), segment, font=font)
                cursor_x = seg_box[2]
        else:
            draw.text((x, cursor_y), line, font=font, fill=default_color)
        cursor_y += line_height
    return cursor_y


def _fit_and_paste(
    canvas: Image.Image,
    image_path: str,
    box: tuple[int, int, int, int],
    cover: bool = False,
) -> None:
    if not image_path or not Path(image_path).exists():
        return
    try:
        src = Image.open(image_path).convert("RGBA")
    except OSError:
        return

    x0, y0, x1, y1 = box
    box_w = max(1, x1 - x0)
    box_h = max(1, y1 - y0)

    if cover:
        scale = max(box_w / src.width, box_h / src.height)
        resized = src.resize(
            (max(1, int(src.width * scale)), max(1, int(src.height * scale))),
            Image.Resampling.LANCZOS,
        )
        left = max(0, (resized.width - box_w) // 2)
        top = max(0, (resized.height - box_h) // 2)
        cropped = resized.crop((left, top, left + box_w, top + box_h))
        canvas.alpha_composite(cropped, dest=(x0, y0))
    else:
        scale = min(box_w / src.width, box_h / src.height)
        resized = src.resize(
            (max(1, int(src.width * scale)), max(1, int(src.height * scale))),
            Image.Resampling.LANCZOS,
        )
        paste_x = x0 + (box_w - resized.width) // 2
        paste_y = y0 + (box_h - resized.height) // 2
        canvas.alpha_composite(resized, dest=(paste_x, paste_y))


def render_slide_pil(
    spec: SlideSpec,
    width: int = 1080,
    height: int = 1350,
) -> Image.Image:
    bg_rgb = _hex_to_rgb(spec.bg_color, (17, 24, 39))
    text_rgb = _hex_to_rgb(spec.text_color, (249, 250, 251))
    accent_rgb = _hex_to_rgb(spec.accent_color, (245, 158, 11))

    canvas = Image.new("RGBA", (width, height), (*bg_rgb, 255))

    if spec.bg_image_path:
        _fit_and_paste(canvas, spec.bg_image_path, (0, 0, width, height), cover=True)
        scrim = Image.new("RGBA", (width, height), (*bg_rgb, 155))
        canvas = Image.alpha_composite(canvas, scrim)

    draw = ImageDraw.Draw(canvas)
    pad = 80
    top_bar_y = 60

    badge_font = _load_font(24, bold=True)
    badge_text = f"0{spec.slide_number}" if spec.slide_number < 10 else str(spec.slide_number)
    draw.rounded_rectangle([pad, top_bar_y, pad + 72, top_bar_y + 44], radius=10, fill=(*accent_rgb, 255))
    draw.text((pad + 18, top_bar_y + 8), badge_text, font=badge_font, fill=(*bg_rgb, 255))

    content_top = top_bar_y + 80
    content_bottom = height - 80

    if spec.placement == "image_left_text_right":
        img_box = (pad, content_top + 40, width // 2 - 20, content_bottom - 40)
        txt_box = (width // 2 + 20, content_top + 40, width - pad, content_bottom - 40)
    elif spec.placement == "image_right_text_left":
        txt_box = (pad, content_top + 40, width // 2 - 20, content_bottom - 40)
        img_box = (width // 2 + 20, content_top + 40, width - pad, content_bottom - 40)
    elif spec.placement == "top_image_bottom_text":
        img_box = (pad, content_top, width - pad, content_top + 420)
        txt_box = (pad, content_top + 460, width - pad, content_bottom)
    else:
        has_fg = bool(spec.fg_image_path and Path(spec.fg_image_path).exists())
        if has_fg:
            img_box = (pad + 120, content_top, width - pad - 120, content_top + 360)
            txt_box = (pad, content_top + 400, width - pad, content_bottom)
        else:
            img_box = None
            txt_box = (pad, content_top + 80, width - pad, content_bottom)

    if img_box is not None and spec.fg_image_path:
        _fit_and_paste(canvas, spec.fg_image_path, img_box, cover=False)
        draw = ImageDraw.Draw(canvas)

    tx0, ty0, tx1, ty1 = txt_box
    max_text_w = max(200, tx1 - tx0)

    hl_font = _load_font(spec.font_size_headline, bold=True)
    body_font = _load_font(spec.font_size_body, bold=False)

    hl_lines = _wrap_text(draw, spec.headline, hl_font, max_text_w)
    body_lines = _wrap_text(draw, spec.body, body_font, max_text_w)

    hl_line_h = int(spec.font_size_headline * 1.2)
    body_line_h = int(spec.font_size_body * 1.35)

    next_y = _draw_wrapped_lines(
        draw=draw,
        lines=hl_lines,
        x=tx0,
        y=ty0,
        line_height=hl_line_h,
        font=hl_font,
        default_color=text_rgb,
        highlight_phrase=spec.highlight_phrase,
        highlight_color=accent_rgb,
    )

    divider_y = next_y + 22
    if divider_y + 24 < ty1:
        draw.rectangle([tx0, divider_y, tx0 + 110, divider_y + 6], fill=(*accent_rgb, 255))
        _draw_wrapped_lines(
            draw=draw,
            lines=body_lines,
            x=tx0,
            y=divider_y + 28,
            line_height=body_line_h,
            font=body_font,
            default_color=text_rgb,
            highlight_phrase=spec.highlight_phrase,
            highlight_color=accent_rgb,
        )

    return canvas.convert("RGB")


def slide_to_png_bytes(img: Image.Image) -> bytes:
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()