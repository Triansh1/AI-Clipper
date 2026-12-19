from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> List[str]:
    words = text.strip().split()
    lines: List[str] = []
    current: List[str] = []
    for w in words:
        trial = " ".join(current + [w])
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_width or not current:
            current.append(w)
        else:
            lines.append(" ".join(current))
            current = [w]
        if len(lines) >= 3:
            break
    if current and len(lines) < 3:
        lines.append(" ".join(current))
    return lines


def generate_hook_banner_png(
    title: str,
    target_size: Tuple[int, int],
    out_path: Path,
    anchor_y_ratio: Optional[float] = None,
) -> Path:
    """
    Render a crisp white rounded-pill opening Hook Title Card (matching viral
    Shorts/Reels style) as a transparent RGBA PNG for FFmpeg compositing during 0-4.2s.
    """
    out_w, out_h = target_size
    img = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    clean_title = (title or "").strip()
    if len(clean_title) > 64:
        clean_title = clean_title[:61].rstrip() + "..."
    if not clean_title:
        img.save(out_path, "PNG")
        return out_path

    font_size = max(26, int(round(out_w * 0.039)))  # ~42px on 1080w -> fits cleanly in top/seam zone
    font = _load_bold_font(font_size)
    max_text_w = int(out_w * 0.84)
    lines = _wrap_text(draw, clean_title, font, max_text_w)[:2]

    pad_x = max(18, int(round(out_w * 0.028)))
    pad_y = max(9, int(round(font_size * 0.25)))
    radius = max(14, int(round(font_size * 0.40)))
    line_gap = max(6, int(round(font_size * 0.16)))

    line_boxes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    total_h = sum((b[3] - b[1]) + pad_y * 2 for b in line_boxes) + max(0, len(lines) - 1) * line_gap

    if anchor_y_ratio is not None and anchor_y_ratio >= 0.20:
        # Center banner cleanly around the Speaker/Gameplay seam (DgjI7egNNgE style)
        y_cursor = max(16, int(round(out_h * anchor_y_ratio - total_h * 0.5)))
    else:
        default_ratio = anchor_y_ratio if anchor_y_ratio is not None else (0.055 if out_h > out_w else 0.06)
        y_cursor = int(out_h * default_ratio)

    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pill_w = tw + pad_x * 2
        pill_h = th + pad_y * 2
        x0 = (out_w - pill_w) // 2
        y0 = y_cursor

        # Soft drop shadow
        draw.rounded_rectangle(
            [x0 + 3, y0 + 5, x0 + pill_w + 3, y0 + pill_h + 5],
            radius=radius,
            fill=(0, 0, 0, 85),
        )
        # White rounded pill
        draw.rounded_rectangle(
            [x0, y0, x0 + pill_w, y0 + pill_h],
            radius=radius,
            fill=(255, 255, 255, 250),
        )
        # Bold black text centered cleanly
        tx = x0 + pad_x - bbox[0]
        ty = y0 + pad_y - bbox[1]
        draw.text((tx, ty), line, font=font, fill=(10, 10, 14, 255))

        y_cursor += pill_h + line_gap

    img.save(out_path, "PNG")
    return out_path
