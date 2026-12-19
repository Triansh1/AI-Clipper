from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from app.config import settings
from app.models import AspectRatio, BrandTemplate, ContentTemplate, SubtitleStyle


CONTENT_TEMPLATE_PROFILES: Dict[ContentTemplate, Dict[str, object]] = {
    ContentTemplate.GENERAL: {
        "label": "General Viral",
        "description": "Balanced hook, emotion, pacing, and shareability scoring.",
        "prompt_focus": "Select diverse viral highlights, strong 1-3s hooks, and emotional moments.",
        "weights": (0.32, 0.28, 0.22, 0.18),
    },
    ContentTemplate.PODCAST: {
        "label": "Podcast / Interview",
        "description": "Prioritizes multi-speaker debates, hot takes, and laughter moments.",
        "prompt_focus": "Prioritize back-and-forth debates, spicy hot takes, surprising confessions, and funny banter.",
        "weights": (0.30, 0.34, 0.16, 0.20),
    },
    ContentTemplate.TUTORIAL: {
        "label": "Tutorial / How-To",
        "description": "Extracts complete actionable steps, tool demos, and pro tips.",
        "prompt_focus": "Select clear, self-contained actionable tutorials, step-by-step workflows, and 'aha' tips.",
        "weights": (0.34, 0.20, 0.24, 0.22),
    },
    ContentTemplate.EXPLAINER: {
        "label": "Deep Explainer",
        "description": "Focuses on crisp storytelling, analogies, and mind-blowing facts.",
        "prompt_focus": "Select compelling explanations, analogies, visualizable concepts, and curiosity gaps.",
        "weights": (0.34, 0.24, 0.20, 0.22),
    },
    ContentTemplate.PROMO: {
        "label": "Promo / Product Launch",
        "description": "Optimizes for bold value propositions, social proof, and CTAs.",
        "prompt_focus": "Select punchy problem-solution hooks, bold results, product reveals, and high-converting CTAs.",
        "weights": (0.38, 0.26, 0.20, 0.16),
    },
    ContentTemplate.STORYTIME: {
        "label": "Storytime / Narrative",
        "description": "Finds full tension-and-payoff personal stories and plot twists.",
        "prompt_focus": "Select complete narrative arcs with strong tension setups and surprising payoffs.",
        "weights": (0.28, 0.32, 0.22, 0.18),
    },
    ContentTemplate.COMEDY: {
        "label": "Comedy / Reactions",
        "description": "Targets setups, punchlines, laughs, and high-energy reactions.",
        "prompt_focus": "Select the funniest jokes, comedic timing, awkward moments, and infectious laughter.",
        "weights": (0.30, 0.36, 0.18, 0.16),
    },
}


STARTER_BRAND_TEMPLATES: List[BrandTemplate] = [
    BrandTemplate(
        id="brand_neon_creator",
        name="Neon Creator",
        primary_color="#FFFFFF",
        highlight_color="#D4FF00",
        outline_color="#09090B",
        subtitle_style=SubtitleStyle.HORMOZI_POP,
        font_size=64,
        aspect_ratio=AspectRatio.VERTICAL,
        watermark_text="@YourHandle",
        cta_badge="FOLLOW FOR MORE",
    ),
    BrandTemplate(
        id="brand_podcast_studio",
        name="Podcast Studio",
        primary_color="#F8FAFC",
        highlight_color="#00F5D4",
        outline_color="#0F172A",
        subtitle_style=SubtitleStyle.KARAOKE_GLOW,
        font_size=60,
        aspect_ratio=AspectRatio.VERTICAL,
        watermark_text="PODCAST CLIPS",
        cta_badge="FULL EP ON YOUTUBE",
    ),
    BrandTemplate(
        id="brand_exec_minimal",
        name="Executive Minimal",
        primary_color="#FFFFFF",
        highlight_color="#60A5FA",
        outline_color="#09090B",
        subtitle_style=SubtitleStyle.MINIMAL_CLEAN,
        font_size=54,
        aspect_ratio=AspectRatio.SQUARE,
        watermark_text="INSIGHTS",
        cta_badge="SAVE THIS",
    ),
]


def _brand_file() -> Path:
    return settings.data_path / "brand_templates.json"


def list_brand_templates() -> List[BrandTemplate]:
    path = _brand_file()
    if not path.exists():
        path.write_text(
            json.dumps([b.model_dump() for b in STARTER_BRAND_TEMPLATES], indent=2),
            encoding="utf-8",
        )
        return list(STARTER_BRAND_TEMPLATES)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return [BrandTemplate.model_validate(item) for item in raw]
    except Exception:
        return list(STARTER_BRAND_TEMPLATES)


def get_brand_template(brand_id: Optional[str]) -> Optional[BrandTemplate]:
    if not brand_id:
        return None
    return next((b for b in list_brand_templates() if b.id == brand_id), None)


def save_brand_template(tpl: BrandTemplate) -> BrandTemplate:
    items = list_brand_templates()
    if not tpl.id:
        tpl = tpl.model_copy(update={"id": f"brand_{uuid.uuid4().hex[:8]}"})
    updated = [b for b in items if b.id != tpl.id]
    updated.append(tpl)
    _brand_file().write_text(
        json.dumps([b.model_dump() for b in updated], indent=2),
        encoding="utf-8",
    )
    return tpl


def delete_brand_template(brand_id: str) -> List[BrandTemplate]:
    items = [b for b in list_brand_templates() if b.id != brand_id]
    _brand_file().write_text(
        json.dumps([b.model_dump() for b in items], indent=2),
        encoding="utf-8",
    )
    return items
