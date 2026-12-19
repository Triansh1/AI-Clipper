from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from app.models import SubtitleCustomization, SubtitleStyle, TranscriptSegment, WordTiming


SPEAKER_COLORS_HEX = [
    "#D4FF00",  # Speaker 1 - Neon Lime
    "#00F5D4",  # Speaker 2 - Cyan
    "#FF6B9D",  # Speaker 3 - Pink
    "#60A5FA",  # Speaker 4 - Sky Blue
]

POWER_KEYWORDS = {
    "secret", "viral", "why", "never", "always", "crazy", "insane", "truth",
    "mistake", "million", "billion", "free", "nobody", "everyone", "shocking",
    "hilarious", "money", "stop", "wait", "actually", "literally", "best", "worst",
}


def _hex_to_ass_bgr(hex_color: str, alpha: int = 0) -> str:
    c = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(c) != 6:
        c = "FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    return f"&H{alpha:02X}{b.upper()}{g.upper()}{r.upper()}"


def _format_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    hrs = int(sec // 3600)
    mins = int((sec % 3600) // 60)
    secs = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _format_srt_time(sec: float) -> str:
    sec = max(0.0, sec)
    hrs = int(sec // 3600)
    mins = int((sec % 3600) // 60)
    secs = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        ms = 999
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def compute_keep_ranges(
    segments: List[TranscriptSegment],
    clip_duration: float,
) -> Optional[List[Tuple[float, float]]]:
    """
    For Text-Based Video Editing: inspect deleted segments/words and return
    the merged [(t0, t1), ...] keep intervals inside [0, clip_duration].
    Returns None if nothing is deleted (full clip kept intact).
    """
    deleted_ranges: List[Tuple[float, float]] = []
    for seg in segments:
        if seg.deleted:
            deleted_ranges.append((max(0.0, seg.start), min(clip_duration, seg.end)))
        else:
            for w in seg.words:
                if w.deleted:
                    deleted_ranges.append((max(0.0, w.start), min(clip_duration, w.end)))

    if not deleted_ranges:
        return None

    # Merge overlapping deleted ranges
    deleted_ranges.sort()
    merged_del: List[Tuple[float, float]] = []
    for ds, de in deleted_ranges:
        if de - ds < 0.08:
            continue
        if merged_del and ds <= merged_del[-1][1] + 0.08:
            merged_del[-1] = (merged_del[-1][0], max(merged_del[-1][1], de))
        else:
            merged_del.append((ds, de))

    if not merged_del:
        return None

    keeps: List[Tuple[float, float]] = []
    cursor = 0.0
    for ds, de in merged_del:
        if ds > cursor + 0.12:
            keeps.append((round(cursor, 3), round(ds, 3)))
        cursor = max(cursor, de)
    if clip_duration > cursor + 0.12:
        keeps.append((round(cursor, 3), round(clip_duration, 3)))

    return keeps if keeps else [(0.0, clip_duration)]


def remap_time_for_keep_ranges(t: float, keep_ranges: Optional[List[Tuple[float, float]]]) -> Optional[float]:
    """Map an original clip-relative timestamp onto the post-cut timeline."""
    if not keep_ranges:
        return t
    acc = 0.0
    for ks, ke in keep_ranges:
        if ks <= t <= ke:
            return round(acc + (t - ks), 3)
        acc += (ke - ks)
    return None


def _active_segments_for_subs(
    segments: List[TranscriptSegment],
    keep_ranges: Optional[List[Tuple[float, float]]],
) -> List[Tuple[str, List[WordTiming]]]:
    """
    Extract non-deleted words with timestamps remapped after text-based cuts,
    and enforce strictly non-overlapping monotonic word/segment timings so
    captions never stack on top of each other (even with rolling YouTube captions).
    """
    raw_entries: List[Tuple[str, float, float, List[WordTiming]]] = []
    for seg in segments:
        if seg.deleted:
            continue
        words = list(seg.words)
        if not words and seg.text.strip():
            tokens = [
                tok for tok in seg.text.strip().split()
                if tok not in {">>", ">", "&gt;&gt;"} and not (tok.startswith("[") and tok.endswith("]"))
            ]
            dur = max(0.2, seg.end - seg.start)
            step = dur / max(1, len(tokens))
            words = [
                WordTiming(
                    word=t,
                    start=round(seg.start + i * step, 3),
                    end=round(seg.start + (i + 1) * step, 3),
                )
                for i, t in enumerate(tokens)
            ]

        kept_words: List[WordTiming] = []
        for w in words:
            if w.deleted:
                continue
            cleaned_w = w.word.replace(">>", "").replace("&gt;&gt;", "").strip()
            if not cleaned_w or (cleaned_w.startswith("[") and cleaned_w.endswith("]")):
                continue
            mid = (w.start + w.end) * 0.5
            ns = remap_time_for_keep_ranges(w.start, keep_ranges)
            ne = remap_time_for_keep_ranges(w.end, keep_ranges)
            if ns is None or ne is None:
                nmid = remap_time_for_keep_ranges(mid, keep_ranges)
                if nmid is None:
                    continue
                ns = max(0.0, nmid - 0.1)
                ne = nmid + 0.1
            kept_words.append(
                w.model_copy(update={"word": cleaned_w, "start": round(ns, 3), "end": round(max(ns + 0.05, ne), 3)})
            )
        if kept_words:
            raw_entries.append(
                (seg.speaker or "Speaker 1", kept_words[0].start, kept_words[-1].end, kept_words)
            )

    raw_entries.sort(key=lambda item: item[1])

    # Clamp overlapping segments/words strictly monotonically
    out: List[Tuple[str, List[WordTiming]]] = []
    prev_end = 0.0
    for idx, (speaker, _, _, kept_words) in enumerate(raw_entries):
        next_start = raw_entries[idx + 1][1] if idx + 1 < len(raw_entries) else 1e9
        seg_start = max(prev_end, kept_words[0].start)
        seg_end = min(kept_words[-1].end, next_start - 0.015) if next_start > seg_start + 0.12 else kept_words[-1].end
        if seg_end <= seg_start + 0.05:
            continue

        # Re-proportion words cleanly inside [seg_start, seg_end] if clamped
        orig_span = max(0.05, kept_words[-1].end - kept_words[0].start)
        new_span = max(0.05, seg_end - seg_start)
        scale = min(1.0, new_span / orig_span)
        adjusted: List[WordTiming] = []
        cursor = seg_start
        for w in kept_words:
            w_dur = max(0.04, (w.end - w.start) * scale)
            ws = max(cursor, seg_start + (w.start - kept_words[0].start) * scale)
            we = min(seg_end, ws + w_dur)
            if we <= ws:
                we = min(seg_end, ws + 0.04)
            if we > ws:
                adjusted.append(w.model_copy(update={"start": round(ws, 3), "end": round(we, 3)}))
                cursor = we
        if adjusted:
            prev_end = adjusted[-1].end
            out.append((speaker, adjusted))
    return out


def _group_words_into_phrases(
    segments: List[TranscriptSegment],
    max_words: int = 4,
    keep_ranges: Optional[List[Tuple[float, float]]] = None,
) -> List[Tuple[str, List[WordTiming]]]:
    phrases: List[Tuple[str, List[WordTiming]]] = []
    for speaker, words in _active_segments_for_subs(segments, keep_ranges):
        for i in range(0, len(words), max(1, max_words)):
            chunk = words[i : i + max(1, max_words)]
            if chunk:
                phrases.append((speaker, chunk))
    return phrases


def generate_srt_file(
    segments: List[TranscriptSegment],
    out_path: Path,
    keep_ranges: Optional[List[Tuple[float, float]]] = None,
) -> Path:
    lines: List[str] = []
    phrases = _group_words_into_phrases(segments, max_words=6, keep_ranges=keep_ranges)
    for idx, (_, chunk) in enumerate(phrases, start=1):
        start_s = _format_srt_time(chunk[0].start)
        end_s = _format_srt_time(chunk[-1].end)
        text = " ".join(w.word for w in chunk)
        lines.append(f"{idx}\n{start_s} --> {end_s}\n{text}\n")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def generate_ass_file(
    segments: List[TranscriptSegment],
    config: SubtitleCustomization,
    play_res: Tuple[int, int],
    out_path: Path,
    keep_ranges: Optional[List[Tuple[float, float]]] = None,
    watermark_text: str = "",
    total_duration: float = 60.0,
) -> Path:
    """
    Generate animated ASS subtitles + optional speaker badges and brand watermark.
    """
    res_w, res_h = play_res
    primary_ass = _hex_to_ass_bgr(config.primary_color, 0)
    highlight_ass = _hex_to_ass_bgr(config.highlight_color, 0)
    outline_ass = _hex_to_ass_bgr(config.outline_color, 0)
    back_ass = "&H78000000"

    scaled_font = max(28, int(round(config.font_size * (res_w / 1080.0))))
    wm_font = max(18, int(round(26 * (res_w / 1080.0))))

    if config.position == "top":
        alignment = 8
        margin_v = int(res_h * 0.12)
    elif config.position == "middle":
        alignment = 5
        margin_v = 20
    else:
        alignment = 2
        margin_v = int(res_h * 0.195)

    is_viral_condensed = config.style in (SubtitleStyle.HORMOZI_POP, SubtitleStyle.NEON_KINETIC)
    font_name = "Impact" if is_viral_condensed else "Arial Black"
    scale_x = 92 if is_viral_condensed else 100
    border_style = 3 if config.style == SubtitleStyle.MINIMAL_CLEAN else 1
    outline_px = 2 if config.style == SubtitleStyle.MINIMAL_CLEAN else 8
    shadow_px = 0 if config.style == SubtitleStyle.MINIMAL_CLEAN else 4

    header = f"""[Script Info]
Title: ViralClip Studio Animated Captions
ScriptType: v4.00+
PlayResX: {res_w}
PlayResY: {res_h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{scaled_font},{primary_ass},{highlight_ass},{outline_ass},{back_ass},-1,0,0,0,{scale_x},100,1,0,{border_style},{outline_px},{shadow_px},{alignment},48,48,{margin_v},1
Style: Watermark,Arial,{wm_font},&H44FFFFFF,&H44FFFFFF,&H88000000,&H00000000,-1,0,0,0,100,100,1,0,1,2,1,9,32,32,28,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    events: List[str] = []
    if watermark_text.strip():
        clean_wm = watermark_text.strip().replace("{", "").replace("}", "")
        events.append(
            f"Dialogue: 1,0:00:00.00,{_format_ass_time(max(1.0, total_duration))},Watermark,,0,0,0,,{clean_wm}"
        )

    if config.enabled:
        phrases = _group_words_into_phrases(
            segments,
            max_words=config.max_words_per_line,
            keep_ranges=keep_ranges,
        )
        last_event_end = 0.0
        for p_idx, (speaker, chunk) in enumerate(phrases):
            next_phrase_start = (
                phrases[p_idx + 1][1][0].start if p_idx + 1 < len(phrases) else 1e9
            )
            phrase_start = max(last_event_end, chunk[0].start)
            phrase_end = min(chunk[-1].end, next_phrase_start - 0.01)
            if phrase_end <= phrase_start + 0.03:
                continue

            sp_num = 1
            try:
                sp_num = int(speaker.split()[-1])
            except Exception:
                sp_num = 1
            sp_hex = SPEAKER_COLORS_HEX[(sp_num - 1) % len(SPEAKER_COLORS_HEX)]
            sp_ass = _hex_to_ass_bgr(sp_hex, 0) if config.show_speaker_label else highlight_ass
            sp_prefix = (
                f"{{\\fs{max(20, int(scaled_font * 0.45))}\\c{sp_ass}}}[{speaker.upper()}]\\N{{\\r}}"
                if config.show_speaker_label
                else ""
            )

            if config.style == SubtitleStyle.HORMOZI_POP:
                for active_idx, active_w in enumerate(chunk):
                    w_start = max(last_event_end, active_w.start)
                    raw_w_end = chunk[active_idx + 1].start if active_idx + 1 < len(chunk) else phrase_end
                    w_end = min(phrase_end, max(w_start + 0.04, raw_w_end))
                    if w_end <= w_start:
                        continue
                    rendered_tokens: List[str] = []
                    for idx, w in enumerate(chunk):
                        word_txt = w.word.upper() if config.uppercase else w.word
                        word_txt = word_txt.replace("{", "").replace("}", "")
                        if idx == active_idx:
                            rendered_tokens.append(
                                f"{{\\c{sp_ass}\\t(0,70,\\fscx114\\fscy114)\\t(70,170,\\fscx100\\fscy100)}}{word_txt}{{\\r}}"
                            )
                        else:
                            rendered_tokens.append(word_txt)
                    events.append(
                        f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{sp_prefix}{' '.join(rendered_tokens)}"
                    )
                    last_event_end = w_end

            elif config.style == SubtitleStyle.KARAOKE_GLOW:
                parts: List[str] = [sp_prefix + "{\\fad(80,80)}"]
                for w in chunk:
                    cs = max(5, int(round((w.end - w.start) * 100)))
                    word_txt = w.word.upper() if config.uppercase else w.word
                    word_txt = word_txt.replace("{", "").replace("}", "")
                    parts.append(f"{{\\kf{cs}}}{word_txt} ")
                events.append(
                    f"Dialogue: 0,{_format_ass_time(phrase_start)},{_format_ass_time(phrase_end)},Default,,0,0,0,,{''.join(parts).strip()}"
                )
                last_event_end = phrase_end

            elif config.style == SubtitleStyle.NEON_KINETIC:
                for active_idx, active_w in enumerate(chunk):
                    w_start = max(last_event_end, active_w.start)
                    raw_w_end = chunk[active_idx + 1].start if active_idx + 1 < len(chunk) else phrase_end
                    w_end = min(phrase_end, max(w_start + 0.04, raw_w_end))
                    if w_end <= w_start:
                        continue
                    rendered_tokens = []
                    for idx, w in enumerate(chunk):
                        word_txt = w.word.upper() if config.uppercase else w.word
                        word_txt = word_txt.replace("{", "").replace("}", "")
                        if idx == active_idx:
                            rendered_tokens.append(
                                f"{{\\c{sp_ass}\\3c{sp_ass}\\bord4\\fscx110\\fscy110}}{word_txt}{{\\r}}"
                            )
                        else:
                            rendered_tokens.append(f"{{\\alpha&H33&}}{word_txt}{{\\r}}")
                    events.append(
                        f"Dialogue: 0,{_format_ass_time(w_start)},{_format_ass_time(w_end)},Default,,0,0,0,,{sp_prefix}{' '.join(rendered_tokens)}"
                    )
                    last_event_end = w_end

            else:
                tokens_out: List[str] = []
                for w in chunk:
                    word_txt = w.word.upper() if config.uppercase else w.word
                    word_txt = word_txt.replace("{", "").replace("}", "")
                    clean_w = "".join(ch for ch in w.word.lower() if ch.isalnum())
                    if config.highlight_keywords and (clean_w in POWER_KEYWORDS or clean_w.isdigit()):
                        tokens_out.append(f"{{\\c{highlight_ass}}}{word_txt}{{\\r}}")
                    else:
                        tokens_out.append(word_txt)
                events.append(
                    f"Dialogue: 0,{_format_ass_time(phrase_start)},{_format_ass_time(phrase_end)},Default,,0,0,0,,{sp_prefix}{{\\fad(90,90)}}{' '.join(tokens_out)}"
                )
                last_event_end = phrase_end

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path
