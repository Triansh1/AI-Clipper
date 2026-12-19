from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Dict, List, Tuple

import httpx

from app.config import RuntimeSecrets
from app.models import TranscriptSegment, WordTiming


# 105+ Supported Languages for Caption Translation & Dubbing
SUPPORTED_LANGUAGES: List[Dict[str, str]] = [
    {"code": "en", "name": "English", "voice": "en-US-AndrewNeural"},
    {"code": "es", "name": "Spanish", "voice": "es-ES-AlvaroNeural"},
    {"code": "fr", "name": "French", "voice": "fr-FR-HenriNeural"},
    {"code": "de", "name": "German", "voice": "de-DE-ConradNeural"},
    {"code": "hi", "name": "Hindi", "voice": "hi-IN-MadhurNeural"},
    {"code": "pt", "name": "Portuguese", "voice": "pt-BR-AntonioNeural"},
    {"code": "ja", "name": "Japanese", "voice": "ja-JP-KeitaNeural"},
    {"code": "ko", "name": "Korean", "voice": "ko-KR-InJoonNeural"},
    {"code": "zh-CN", "name": "Chinese (Simplified)", "voice": "zh-CN-YunxiNeural"},
    {"code": "zh-TW", "name": "Chinese (Traditional)", "voice": "zh-TW-YunJheNeural"},
    {"code": "ar", "name": "Arabic", "voice": "ar-SA-HamedNeural"},
    {"code": "ru", "name": "Russian", "voice": "ru-RU-DmitryNeural"},
    {"code": "it", "name": "Italian", "voice": "it-IT-DiegoNeural"},
    {"code": "nl", "name": "Dutch", "voice": "nl-NL-MaartenNeural"},
    {"code": "tr", "name": "Turkish", "voice": "tr-TR-AhmetNeural"},
    {"code": "pl", "name": "Polish", "voice": "pl-PL-MarekNeural"},
    {"code": "vi", "name": "Vietnamese", "voice": "vi-VN-NamMinhNeural"},
    {"code": "th", "name": "Thai", "voice": "th-TH-NiwatNeural"},
    {"code": "id", "name": "Indonesian", "voice": "id-ID-ArdiNeural"},
    {"code": "ms", "name": "Malay", "voice": "ms-MY-OsmanNeural"},
    {"code": "tl", "name": "Filipino / Tagalog", "voice": "fil-PH-AngeloNeural"},
    {"code": "ta", "name": "Tamil", "voice": "ta-IN-ValluvarNeural"},
    {"code": "te", "name": "Telugu", "voice": "te-IN-MohanNeural"},
    {"code": "bn", "name": "Bengali", "voice": "bn-IN-BashkarNeural"},
    {"code": "mr", "name": "Marathi", "voice": "mr-IN-ManoharNeural"},
    {"code": "gu", "name": "Gujarati", "voice": "gu-IN-NiranjanNeural"},
    {"code": "kn", "name": "Kannada", "voice": "kn-IN-GaganNeural"},
    {"code": "ml", "name": "Malayalam", "voice": "ml-IN-MidhunNeural"},
    {"code": "pa", "name": "Punjabi", "voice": "pa-IN-OjasNeural"},
    {"code": "ur", "name": "Urdu", "voice": "ur-PK-AsadNeural"},
    {"code": "uk", "name": "Ukrainian", "voice": "uk-UA-OstapNeural"},
    {"code": "sv", "name": "Swedish", "voice": "sv-SE-MattiasNeural"},
    {"code": "no", "name": "Norwegian", "voice": "nb-NO-FinnNeural"},
    {"code": "da", "name": "Danish", "voice": "da-DK-JeppeNeural"},
    {"code": "fi", "name": "Finnish", "voice": "fi-FI-HarriNeural"},
    {"code": "el", "name": "Greek", "voice": "el-GR-NestorasNeural"},
    {"code": "he", "name": "Hebrew", "voice": "he-IL-AvriNeural"},
    {"code": "cs", "name": "Czech", "voice": "cs-CZ-AntoninNeural"},
    {"code": "ro", "name": "Romanian", "voice": "ro-RO-EmilNeural"},
    {"code": "hu", "name": "Hungarian", "voice": "hu-HU-TamasNeural"},
    {"code": "bg", "name": "Bulgarian", "voice": "bg-BG-BorislavNeural"},
    {"code": "hr", "name": "Croatian", "voice": "hr-HR-SreckoNeural"},
    {"code": "sk", "name": "Slovak", "voice": "sk-SK-LukasNeural"},
    {"code": "sl", "name": "Slovenian", "voice": "sl-SI-RokNeural"},
    {"code": "sr", "name": "Serbian", "voice": "sr-RS-NicholasNeural"},
    {"code": "lt", "name": "Lithuanian", "voice": "lt-LT-LeonasNeural"},
    {"code": "lv", "name": "Latvian", "voice": "lv-LV-NilsNeural"},
    {"code": "et", "name": "Estonian", "voice": "et-EE-KertNeural"},
    {"code": "ca", "name": "Catalan", "voice": "ca-ES-EnricNeural"},
    {"code": "gl", "name": "Galician", "voice": "gl-ES-RoiNeural"},
    {"code": "eu", "name": "Basque", "voice": "eu-ES-AnderNeural"},
    {"code": "af", "name": "Afrikaans", "voice": "af-ZA-WillemNeural"},
    {"code": "sw", "name": "Swahili", "voice": "sw-KE-RafikiNeural"},
    {"code": "zu", "name": "Zulu", "voice": "zu-ZA-ThembaNeural"},
    {"code": "am", "name": "Amharic", "voice": "am-ET-AmehaNeural"},
    {"code": "fa", "name": "Persian", "voice": "fa-IR-FaridNeural"},
    {"code": "ps", "name": "Pashto", "voice": "ps-AF-GulNawazNeural"},
    {"code": "ne", "name": "Nepali", "voice": "ne-NP-SagarNeural"},
    {"code": "si", "name": "Sinhala", "voice": "si-LK-SameeraNeural"},
    {"code": "my", "name": "Burmese", "voice": "my-MM-ThihaNeural"},
    {"code": "km", "name": "Khmer", "voice": "km-KH-PisethNeural"},
    {"code": "lo", "name": "Lao", "voice": "lo-LA-ChanthavongNeural"},
    {"code": "ka", "name": "Georgian", "voice": "ka-GE-GiorgiNeural"},
    {"code": "hy", "name": "Armenian", "voice": "hy-AM-HaykNeural"},
    {"code": "az", "name": "Azerbaijani", "voice": "az-AZ-BabekNeural"},
    {"code": "kk", "name": "Kazakh", "voice": "kk-KZ-DauletNeural"},
    {"code": "uz", "name": "Uzbek", "voice": "uz-UZ-SardorNeural"},
    {"code": "mn", "name": "Mongolian", "voice": "mn-MN-BataaNeural"},
    {"code": "sq", "name": "Albanian", "voice": "sq-AL-IlirNeural"},
    {"code": "bs", "name": "Bosnian", "voice": "bs-BA-GoranNeural"},
    {"code": "mk", "name": "Macedonian", "voice": "mk-MK-AleksandarNeural"},
    {"code": "is", "name": "Icelandic", "voice": "is-IS-GunnarNeural"},
    {"code": "ga", "name": "Irish", "voice": "ga-IE-ColmNeural"},
    {"code": "cy", "name": "Welsh", "voice": "cy-GB-AledNeural"},
    {"code": "mt", "name": "Maltese", "voice": "mt-MT-JosephNeural"},
    {"code": "so", "name": "Somali", "voice": "so-SO-MuuseNeural"},
    {"code": "jv", "name": "Javanese", "voice": "jv-ID-DimasNeural"},
    {"code": "su", "name": "Sundanese", "voice": "su-ID-JajangNeural"},
    {"code": "as", "name": "Assamese", "voice": "as-IN-BiswajitNeural"},
    {"code": "or", "name": "Odia", "voice": "or-IN-SukantNeural"},
    {"code": "sd", "name": "Sindhi", "voice": "ur-PK-AsadNeural"},
    {"code": "kmr", "name": "Kurdish", "voice": "tr-TR-AhmetNeural"},
    {"code": "tg", "name": "Tajik", "voice": "ru-RU-DmitryNeural"},
    {"code": "ky", "name": "Kyrgyz", "voice": "ru-RU-DmitryNeural"},
    {"code": "tk", "name": "Turkmen", "voice": "tr-TR-AhmetNeural"},
    {"code": "be", "name": "Belarusian", "voice": "ru-RU-DmitryNeural"},
    {"code": "lb", "name": "Luxembourgish", "voice": "de-DE-ConradNeural"},
    {"code": "gd", "name": "Scottish Gaelic", "voice": "en-GB-RyanNeural"},
    {"code": "fy", "name": "Frisian", "voice": "nl-NL-MaartenNeural"},
    {"code": "yi", "name": "Yiddish", "voice": "de-DE-ConradNeural"},
    {"code": "haw", "name": "Hawaiian", "voice": "en-US-AndrewNeural"},
    {"code": "sm", "name": "Samoan", "voice": "en-US-AndrewNeural"},
    {"code": "mi", "name": "Maori", "voice": "en-NZ-MitchellNeural"},
    {"code": "mg", "name": "Malagasy", "voice": "fr-FR-HenriNeural"},
    {"code": "ny", "name": "Chichewa", "voice": "en-US-AndrewNeural"},
    {"code": "sn", "name": "Shona", "voice": "en-US-AndrewNeural"},
    {"code": "st", "name": "Sesotho", "voice": "en-US-AndrewNeural"},
    {"code": "xh", "name": "Xhosa", "voice": "zu-ZA-ThembaNeural"},
    {"code": "yo", "name": "Yoruba", "voice": "en-NG-AbeoNeural"},
    {"code": "ig", "name": "Igbo", "voice": "en-NG-AbeoNeural"},
    {"code": "ha", "name": "Hausa", "voice": "en-NG-AbeoNeural"},
    {"code": "eo", "name": "Esperanto", "voice": "en-US-AndrewNeural"},
    {"code": "la", "name": "Latin", "voice": "it-IT-DiegoNeural"},
    {"code": "ht", "name": "Haitian Creole", "voice": "fr-FR-HenriNeural"},
    {"code": "ceb", "name": "Cebuano", "voice": "fil-PH-AngeloNeural"},
]

_VOICE_MAP: Dict[str, str] = {item["code"].lower(): item["voice"] for item in SUPPORTED_LANGUAGES}
_NAME_MAP: Dict[str, str] = {item["code"].lower(): item["name"] for item in SUPPORTED_LANGUAGES}


def _retime_words(text: str, start: float, end: float) -> List[WordTiming]:
    tokens = [t for t in text.split() if t]
    if not tokens:
        return []
    dur = max(0.2, end - start)
    step = dur / len(tokens)
    return [
        WordTiming(
            word=tok,
            start=round(start + i * step, 3),
            end=round(start + (i + 1) * step, 3),
            confidence=0.95,
        )
        for i, tok in enumerate(tokens)
    ]


def _translate_gtx_free(texts: List[str], target_lang: str) -> List[str]:
    """Zero-key neural translation via public Google Translate endpoint."""
    translated: List[str] = []
    with httpx.Client(timeout=10.0) as client:
        for txt in texts:
            if not txt.strip():
                translated.append(txt)
                continue
            r = client.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "auto", "tl": target_lang, "dt": "t", "q": txt},
            )
            if r.status_code == 200:
                data = r.json()
                parts = "".join(chunk[0] for chunk in (data[0] or []) if chunk and chunk[0])
                translated.append(parts or txt)
            else:
                translated.append(txt)
    return translated


def translate_transcript_segments(
    segments: List[TranscriptSegment],
    target_language: str,
    secrets: RuntimeSecrets,
) -> List[TranscriptSegment]:
    """Translate clip transcript segments into `target_language` preserving exact timings."""
    if not segments:
        return []

    lang_code = target_language.strip()
    lang_name = _NAME_MAP.get(lang_code.lower(), lang_code)
    texts = [s.text for s in segments]
    translated_texts: List[str] | None = None

    # 1. Try Gemini / OpenAI if configured for contextual slang/idiom-aware translation
    if secrets.gemini_api_key:
        try:
            from google import genai

            client = genai.Client(api_key=secrets.gemini_api_key)
            prompt = (
                f"Translate these short-form video subtitle lines naturally into {lang_name} ({lang_code}). "
                "Return ONLY a JSON array of translated strings in the exact same order and count.\n\n"
                + json.dumps(texts, ensure_ascii=False)
            )
            try:
                res = client.interactions.create(model=secrets.gemini_model, input=prompt)
                raw = res.output_text or ""
            except Exception:
                res = client.models.generate_content(model=secrets.gemini_model, contents=prompt)
                raw = res.text or ""
            start_i = raw.find("[")
            end_i = raw.rfind("]") + 1
            if start_i >= 0 and end_i > start_i:
                parsed = json.loads(raw[start_i:end_i])
                if isinstance(parsed, list) and len(parsed) == len(texts):
                    translated_texts = [str(x) for x in parsed]
        except Exception:
            translated_texts = None

    if translated_texts is None and secrets.openai_api_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=secrets.openai_api_key)
            res = client.chat.completions.create(
                model=secrets.openai_model,
                messages=[
                    {
                        "role": "system",
                        "content": f"Translate subtitle lines into {lang_name}. Return a JSON object {{\"lines\": [...]}} matching exact count.",
                    },
                    {"role": "user", "content": json.dumps(texts, ensure_ascii=False)},
                ],
                response_format={"type": "json_object"},
            )
            obj = json.loads(res.choices[0].message.content or "{}")
            lines = obj.get("lines")
            if isinstance(lines, list) and len(lines) == len(texts):
                translated_texts = [str(x) for x in lines]
        except Exception:
            translated_texts = None

    # 2. Zero-key fallback
    if translated_texts is None:
        try:
            translated_texts = _translate_gtx_free(texts, lang_code)
        except Exception:
            translated_texts = texts

    out: List[TranscriptSegment] = []
    for seg, new_txt in zip(segments, translated_texts):
        clean = (new_txt or seg.text).strip()
        out.append(
            seg.model_copy(
                update={
                    "text": clean,
                    "words": _retime_words(clean, seg.start, seg.end),
                }
            )
        )
    return out


async def _synth_edge_tts(text: str, voice: str, out_mp3: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text, voice)
    await comm.save(str(out_mp3))


def generate_dubbed_audio(
    segments: List[TranscriptSegment],
    target_language: str,
    out_mp3: Path,
) -> Path:
    """
    Generate neural AI dubbed voiceover audio in `target_language` via edge-tts.
    """
    active_lines = [s.text.strip() for s in segments if not s.deleted and s.text.strip()]
    full_text = " ".join(active_lines)
    if not full_text:
        raise ValueError("No active transcript text available to dub.")

    voice = _VOICE_MAP.get(target_language.strip().lower(), "en-US-AndrewNeural")
    asyncio.run(_synth_edge_tts(full_text, voice, out_mp3))
    if not out_mp3.exists() or out_mp3.stat().st_size == 0:
        raise RuntimeError("AI dubbing audio synthesis produced an empty file.")
    return out_mp3
