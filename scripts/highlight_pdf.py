#!/usr/bin/env python3
"""
LexCite PDF Highlighter (PyMuPDF)
- Finds multi-line Chinese phrases accurately using character-level bounding boxes
- Draws semi-transparent highlighters + left-margin solid bars matching stance card colors
- Crops local context around the highlighted region and saves high-DPI PNGs
"""
import json
import pathlib
import re
import sys
import pymupdf
from PIL import Image


# Colors matching LexCite UI stance cards
STANCE_COLORS = {
    "aligned": (0.063, 0.725, 0.506),        # Emerald #10b981
    "partial": (0.961, 0.620, 0.043),        # Amber   #f59e0b
    "indirect_lower": (0.055, 0.647, 0.914), # Sky     #0ea5e9
    "reasoning": (0.388, 0.400, 0.945),      # Indigo  #6366f1
}

_AUTO_REDACT_CACHE: dict[tuple[int, int, str], list[str]] = {}

_NON_REDACT_WORDS = {
    "判決", "裁定", "法院", "法庭", "檢察", "律師", "公司", "銀行", "政府", "機關",
    "機構", "協會", "基金會", "合夥", "商行", "企業", "工程", "科技", "開發", "國際",
    "上訴", "被上", "原審", "本院", "證人", "訴外", "第三", "法定", "訴訟", "代理",
    "所有", "應有", "共有", "承受", "原名", "共同", "送達", "代收", "信託", "債權",
    "債務", "台灣", "臺灣", "中華", "民國", "姓名", "如下", "主文", "事實", "理由",
    "聯合", "地政", "法律", "財團", "社團", "商業", "房屋", "不動", "系爭", "第一",
    "第二", "第三", "敗訴", "勝訴", "廢棄", "先位", "備位", "自承", "在卷", "被告",
    "原告", "負擔", "繳納", "有利", "無論", "信任", "上開", "部分", "主文", "請求",
    # 2026-12-17 KSHM-115-交上易-52: "被告之行為／之自白／犯罪" were taken as names.
    "犯罪", "行為", "自白", "檢測", "酒測",
}


def extract_redact_names_from_doc(doc: pymupdf.Document) -> list[str]:
    """Extract natural person names and legal entity names from the PDF for default de-identification."""
    cache_key = (id(doc), len(doc), getattr(doc, "name", "") or "")
    if cache_key in _AUTO_REDACT_CACHE:
        return _AUTO_REDACT_CACHE[cache_key]

    full_text = "\n".join(page.get_text("text") for page in doc)
    names: set[str] = set()

    header_end = re.search(r"(?:上列當事人間|主\s*文)", full_text)
    header = full_text[: header_end.start()] if header_end else full_text[:1500]

    role_line_re = re.compile(
        r"^(?:兼\s*)?(?:上\s*訴\s*人|被\s*上\s*訴\s*人|原\s*告|被\s*告|聲\s*請\s*人|相\s*對\s*人|"
        r"再\s*審\s*原\s*告|再\s*審\s*被\s*告|法\s*定\s*代\s*理\s*人|訴\s*訟\s*代\s*理\s*人|"
        r"複\s*代\s*理\s*人|辯\s*護\s*人|告\s*訴\s*人|自\s*訴\s*人|參\s*加\s*人|選\s*定\s*當\s*事\s*人|"
        r"視\s*同\s*上\s*訴\s*人|追\s*加\s*原\s*告|追\s*加\s*被\s*告)"
        r"[\s\u3000:：]*(?:即[\s\u3000]*)?([\u4e00-\u9fff](?:[\s\u3000]?[\u4e00-\u9fff]){1,3})"
    )
    in_party_block = False
    for raw_ln in header.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        ln_no_lawyer = re.sub(r"\s*律師.*$", "", ln)
        m = role_line_re.match(ln_no_lawyer)
        if m:
            in_party_block = True
            cand = re.sub(r"[\s\u3000]+", "", m.group(1))
            cand = re.sub(r"(?:律師|即|等)$", "", cand)
            if 2 <= len(cand) <= 4 and not any(w in cand for w in _NON_REDACT_WORDS):
                names.add(cand)
        elif in_party_block and raw_ln[:1].isspace():
            m_cont = re.match(
                r"^(?:即[\s\u3000]*)?([\u4e00-\u9fff](?:[\s\u3000]?[\u4e00-\u9fff]){1,3})(?:\s|$|律師|（|\()",
                ln_no_lawyer,
            )
            if m_cont:
                cand = re.sub(r"[\s\u3000]+", "", m_cont.group(1))
                cand = re.sub(r"(?:律師|即|等)$", "", cand)
                if 2 <= len(cand) <= 4 and not any(w in cand for w in _NON_REDACT_WORDS):
                    names.add(cand)

        for m_alias in re.finditer(r"(?:原名|即)\s*([\u4e00-\u9fff]{2,4})(?=[）)之\s]|$)", ln):
            cand = m_alias.group(1)
            if 2 <= len(cand) <= 4 and not any(w in cand for w in _NON_REDACT_WORDS):
                names.add(cand)

    # Body role mentions (natural persons)
    compact_text = re.sub(r"[\s\u3000]+", "", full_text)
    for m in re.finditer(
        r"(?<!以)(?:上訴人|被上訴人|原告|被告|聲請人|相對人|訴外人|證人|共有人|第三人|被繼承人)(?![為在自部一上負繳有無論信之犯])([\u4e00-\u9fff]{2,4})(?=[、，。於與係及為稱向對在之曾將（(]|$)",
        compact_text,
    ):
        cand = m.group(1)
        if 2 <= len(cand) <= 4 and not any(w in cand for w in _NON_REDACT_WORDS):
            names.add(cand)

    # Legal entities (banks, companies, foundations, associations, firms)
    known_persons = list(names)
    for m in re.finditer(
        r"([\u4e00-\u9fff]{2,14}(?:股份有限公司|有限公司|商業銀行|銀行|信用合作社|基金會|協會))",
        compact_text,
    ):
        ent = m.group(1)
        ent = re.sub(r"^.*?(?:之|向|於|在|與|及|對|為|由|自|經|至)", "", ent)
        for p in known_persons:
            if ent.startswith(p) and len(ent) > len(p) + 2:
                ent = ent[len(p):]
        if len(ent) >= 4 and not ent.startswith(("該", "系爭", "本件", "上開", "前開")) and ent not in {"商業銀行"}:
            names.add(ent)

    result = sorted(names, key=len, reverse=True)
    _AUTO_REDACT_CACHE[cache_key] = result
    return result


def extract_char_stream(page: pymupdf.Page):
    """Return (flat_text, char_rects) skipping whitespace so line wraps never break matching."""
    chars = []
    rects = []
    raw = page.get_text("rawdict")
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                for ch in span.get("chars", []):
                    c = ch.get("c", "")
                    if not c or c.isspace():
                        continue
                    chars.append(c)
                    rects.append(pymupdf.Rect(ch["bbox"]))
    return "".join(chars), rects


def find_phrase_line_rects(page: pymupdf.Page, phrase: str):
    """Find per-line bounding Rects for a phrase even across line breaks."""
    clean_phrase = re.sub(r"\s+", "", phrase)
    if not clean_phrase:
        return []
    flat_text, char_rects = extract_char_stream(page)
    idx = flat_text.find(clean_phrase)
    if idx == -1:
        return []

    matched = char_rects[idx : idx + len(clean_phrase)]
    line_rects = []
    current = pymupdf.Rect(matched[0])
    for r in matched[1:]:
        # Same visual line if vertical overlap / y0 is close
        if abs(r.y0 - current.y0) <= 6 and abs(r.y1 - current.y1) <= 6:
            current |= r
        else:
            line_rects.append(current)
            current = pymupdf.Rect(r)
    line_rects.append(current)
    return line_rects


def highlight_region(
    doc: pymupdf.Document,
    page_num_1based: int,
    block_start_anchor: str,
    block_end_anchor: str,
    block_stance: str,
    highlights: list[tuple[str, str]],
    out_path: pathlib.Path,
    underlines: list[tuple[str, str]] | None = None,
    reason_label: str | None = None,
    redact_names: list[str] | None = None,
    context_pad_y: float = 65.0,
    dpi: int = 200,
):
    page = doc[page_num_1based - 1]
    start_rects = find_phrase_line_rects(page, block_start_anchor)
    end_rects = find_phrase_line_rects(page, block_end_anchor)

    if not start_rects or not end_rects:
        raise RuntimeError(
            f"Page {page_num_1based}: anchor not found "
            f"(start={bool(start_rects)}, end={bool(end_rects)})"
        )

    all_block_rects = start_rects + end_rects
    y_top = min(r.y0 for r in all_block_rects)
    y_bottom = max(r.y1 for r in all_block_rects)

    # Determine left margin of the text body on this page
    _, all_char_rects = extract_char_stream(page)
    body_left = min(
        (r.x0 for r in all_char_rects if y_top - 10 <= r.y0 <= y_bottom + 10),
        default=55.0,
    )
    body_right = max(
        (r.x1 for r in all_char_rects if y_top - 10 <= r.y0 <= y_bottom + 10),
        default=page.rect.width - 55.0,
    )

    bar_color = STANCE_COLORS.get(block_stance, STANCE_COLORS["aligned"])

    # 1. Subtle outer tint box + solid left-margin bar for the whole paragraph range
    shape = page.new_shape()
    outer_rect = pymupdf.Rect(body_left - 10, y_top - 4, body_right + 8, y_bottom + 4)
    shape.draw_rect(outer_rect)
    shape.finish(
        color=bar_color,
        fill=bar_color,
        fill_opacity=0.05,
        width=0.6,
        stroke_opacity=0.35,
    )
    # Solid left bar
    bar_rect = pymupdf.Rect(body_left - 12, y_top - 4, body_left - 7.5, y_bottom + 4)
    shape.draw_rect(bar_rect)
    shape.finish(color=bar_color, fill=bar_color, fill_opacity=0.95, width=0)

    # 1b. Black dashed circle annotation for reason number (1, 2, 3, 4...)
    if reason_label:
        cx = body_left + 28.0
        cy = y_top + 9.0
        radius = 10.5
        black = (0.06, 0.09, 0.16)
        shape.draw_circle(pymupdf.Point(cx, cy), radius)
        shape.finish(
            color=black,
            fill=(1.0, 1.0, 1.0),
            fill_opacity=0.98,
            width=1.4,
            dashes="[3 2] 0",
        )
        # Center single/double digit inside circle
        x_offset = 3.2 * len(reason_label)
        shape.insert_text(
            pymupdf.Point(cx - x_offset, cy + 4.0),
            reason_label,
            fontsize=11,
            fontname="helv",
            color=black,
        )

    # 1c. Solid underline for cited judgment case numbers
    if underlines:
        for phrase, stance in underlines:
            u_rects = find_phrase_line_rects(page, phrase)
            if not u_rects:
                print(f"[warn] Page {page_num_1based}: underline phrase not found: {phrase[:24]}...")
                continue
            u_color = STANCE_COLORS.get(stance, STANCE_COLORS["aligned"])
            for r in u_rects:
                y_line = r.y1 + 1.4
                shape.draw_line(pymupdf.Point(r.x0, y_line), pymupdf.Point(r.x1, y_line))
                shape.finish(color=u_color, width=1.8, stroke_opacity=0.98)

    shape.commit()

    # 2. Semi-transparent highlighter on cited substantive text
    for phrase, stance in highlights:
        h_rects = find_phrase_line_rects(page, phrase)
        if not h_rects:
            print(f"[warn] Page {page_num_1based}: phrase not found: {phrase[:24]}...")
            continue
        color = STANCE_COLORS.get(stance, STANCE_COLORS["aligned"])
        for r in h_rects:
            annot = page.add_highlight_annot(r)
            annot.set_colors(stroke=color)
            annot.set_opacity(0.38)
            annot.update()

    # 2b. Character-level de-identification (auto-extracted by default; pass redact_names=[] to disable)
    if redact_names is None:
        effective_redact_names = extract_redact_names_from_doc(doc)
    elif len(redact_names) > 0:
        effective_redact_names = sorted(
            set(extract_redact_names_from_doc(doc)) | set(redact_names),
            key=len,
            reverse=True,
        )
    else:
        effective_redact_names = []

    if effective_redact_names:
        flat_text, char_rects = extract_char_stream(page)
        r_shape = page.new_shape()
        for name in effective_redact_names:
            clean_name = re.sub(r"\s+", "", name)
            if len(clean_name) < 2:
                continue
            start_pos = 0
            while True:
                idx = flat_text.find(clean_name, start_pos)
                if idx == -1:
                    break
                mid_indices = [idx + 1] if len(clean_name) == 2 else list(range(idx + 1, idx + len(clean_name) - 1))
                for mi in mid_indices:
                    r = pymupdf.Rect(char_rects[mi])
                    pad_r = pymupdf.Rect(r.x0 - 0.8, r.y0 - 0.8, r.x1 + 0.8, r.y1 + 0.8)
                    r_shape.draw_rect(pad_r)
                    r_shape.finish(color=None, fill=(1.0, 1.0, 1.0), fill_opacity=1.0, width=0)
                    cx = (r.x0 + r.x1) / 2.0
                    cy = (r.y0 + r.y1) / 2.0
                    rad = min(r.width, r.height) * 0.34
                    r_shape.draw_circle(pymupdf.Point(cx, cy), rad)
                    r_shape.finish(color=(0.15, 0.15, 0.15), fill=None, width=1.0)
                start_pos = idx + len(clean_name)
        r_shape.commit()

    # 3. Crop local context around the highlighted block
    crop_y0 = max(24.0, y_top - context_pad_y)
    crop_y1 = min(page.rect.height - 24.0, y_bottom + context_pad_y)
    crop_x0 = max(12.0, body_left - 44.0)
    crop_x1 = min(page.rect.width - 18.0, body_right + 24.0)
    clip = pymupdf.Rect(crop_x0, crop_y0, crop_x1, crop_y1)

    pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out_path))
    print(f"Saved {out_path} ({pix.width}x{pix.height})")


def highlight_cross_page_region(
    doc: pymupdf.Document,
    page1_num: int,
    p1_start_anchor: str,
    p1_end_anchor: str,
    page2_num: int,
    p2_start_anchor: str,
    p2_end_anchor: str,
    block_stance: str,
    highlights_p1: list[tuple[str, str]],
    highlights_p2: list[tuple[str, str]],
    out_path: pathlib.Path,
    underlines_p1: list[tuple[str, str]] | None = None,
    underlines_p2: list[tuple[str, str]] | None = None,
    reason_label: str | None = None,
    redact_names: list[str] | None = None,
    dpi: int = 200,
):
    """Render two consecutive page crops and stitch them vertically."""
    tmp1 = out_path.with_name(f"_tmp_p1_{out_path.name}")
    tmp2 = out_path.with_name(f"_tmp_p2_{out_path.name}")
    highlight_region(
        doc,
        page_num_1based=page1_num,
        block_start_anchor=p1_start_anchor,
        block_end_anchor=p1_end_anchor,
        block_stance=block_stance,
        reason_label=reason_label,
        highlights=highlights_p1,
        underlines=underlines_p1,
        redact_names=redact_names,
        out_path=tmp1,
        context_pad_y=45.0,
        dpi=dpi,
    )
    highlight_region(
        doc,
        page_num_1based=page2_num,
        block_start_anchor=p2_start_anchor,
        block_end_anchor=p2_end_anchor,
        block_stance=block_stance,
        reason_label=None,
        highlights=highlights_p2,
        underlines=underlines_p2,
        redact_names=redact_names,
        out_path=tmp2,
        context_pad_y=45.0,
        dpi=dpi,
    )
    im1 = Image.open(tmp1)
    im2 = Image.open(tmp2)
    w = max(im1.width, im2.width)
    stitched = Image.new("RGB", (w, im1.height + im2.height + 4), (241, 245, 249))
    stitched.paste(im1, (0, 0))
    stitched.paste(im2, (0, im1.height + 4))
    stitched.save(str(out_path))
    tmp1.unlink(missing_ok=True)
    tmp2.unlink(missing_ok=True)
    print(f"Stitched cross-page {out_path} ({stitched.width}x{stitched.height})")


def build_screenshot_filename(cited_id: str, page_tag: str, occ_idx: int) -> str:
    """Standardized encoding rule: <cited_id>__p<page_tag>__o<occ>.png"""
    return f"{cited_id}__p{page_tag}__o{occ_idx}.png"


if __name__ == "__main__":
    pdf_file = sys.argv[1]
    out_dir = pathlib.Path(sys.argv[2])

    # Each tuple: (cited_id, page_num, occ_idx, reason_label, block_stance, start_anchor, end_anchor, highlights)
    jobs = [
        (
            "TNDV-112-訴-585",
            1,
            1,
            None,
            "indirect_lower",
            "上列當事人間請求確認通行權存在等事件",
            "判決如下：",
            [("臺灣臺南地方法院112年度訴字第585號第一審判決", "indirect_lower")],
        ),
        (
            "TNDV-112-訴-585",
            4,
            2,
            None,
            "indirect_lower",
            "三、原審為上訴人敗訴之判決",
            "不在本件審理範圍。）",
            [("三、原審為上訴人敗訴之判決，上訴人不服，提起上訴", "indirect_lower")],
        ),
        (
            "TNDV-112-訴-585",
            19,
            3,
            None,
            "indirect_lower",
            "七、綜上所述",
            "應併予駁回。",
            [("原判決因而為上訴人敗訴之判決，經核並無不合。", "indirect_lower")],
        ),
        (
            "TPSV-107-台上-1445",
            8,
            1,
            "1",
            "aligned",
            "惟若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時",
            "本院應受上訴人聲明所拘束，先予敘明。",
            [
                (
                    "惟若主張有通行權之人或異議之人請求對特定之處所及方法確認其有無通過之權時，則非形成之訴，而為確認之訴，此際，法院即應受當事人聲明之拘束（最高法院107年度台上字第1445號民事裁定意旨參照）。",
                    "aligned",
                )
            ],
        ),
        (
            "TPSV-105-台上-187",
            8,
            1,
            "2",
            "aligned",
            "次按鄰地通行權為土地所有權之擴張",
            "83年度台上字第1606號民事判決意旨參照）。",
            [
                (
                    "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地（最高法院105年度台上字第187號",
                    "aligned",
                )
            ],
        ),
        (
            "TPSV-95-台上-2653",
            8,
            1,
            "2",
            "partial",
            "次按鄰地通行權為土地所有權之擴張",
            "83年度台上字第1606號民事判決意旨參照）。",
            [
                (
                    "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地",
                    "partial",
                ),
                ("95年度台上字第2653號", "partial"),
            ],
        ),
        (
            "TPSV-83-台上-1606",
            8,
            1,
            "2",
            "aligned",
            "次按鄰地通行權為土地所有權之擴張",
            "83年度台上字第1606號民事判決意旨參照）。",
            [
                (
                    "故鄰地如已有通路且能通行汽車，要不能以該通路與建築法或建築技術之規定不合，而要求通行其鄰地",
                    "aligned",
                ),
                ("83年度台上字第1606號民事判決意旨參照", "aligned"),
            ],
        ),
        (
            "TPSV-109-台上-718",
            9,
            1,
            "2",
            "aligned",
            "再按民法物權編規定鄰地通行權之功能",
            "（最高法院109年度台上字第718號民事判決意旨參照）。",
            [
                (
                    "並不在解決建築設計施工編第五章特定建築物之興建規劃或通行問題（最高法院109年度台上字第718號民事判決意旨參照）。",
                    "aligned",
                )
            ],
        ),
        (
            "TPSV-111-台上-77",
            9,
            1,
            "2",
            "aligned",
            "復按建築技術規則等法規命令",
            "（最高法院111年度台上字第77號、110年度台上字第2771號民事判決意旨參照）。",
            [
                (
                    "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。",
                    "aligned",
                ),
                ("最高法院111年度台上字第77號", "aligned"),
            ],
        ),
        (
            "TPSV-110-台上-2771",
            9,
            1,
            "2",
            "aligned",
            "復按建築技術規則等法規命令",
            "（最高法院111年度台上字第77號、110年度台上字第2771號民事判決意旨參照）。",
            [
                (
                    "且周圍地所有人並無犧牲自己重大財產權利益，以實現袋地所有人最大經濟利益之義務。",
                    "aligned",
                ),
                ("110年度台上字第2771號民事判決意旨參照", "aligned"),
            ],
        ),
    ]

    for (
        cited_id,
        page_num,
        occ_idx,
        reason_label,
        block_stance,
        start_a,
        end_a,
        hls,
    ) in jobs:
        fname = build_screenshot_filename(cited_id, f"{page_num:02d}", occ_idx)
        with pymupdf.open(pdf_file) as doc:
            highlight_region(
                doc,
                page_num_1based=page_num,
                block_start_anchor=start_a,
                block_end_anchor=end_a,
                block_stance=block_stance,
                reason_label=reason_label,
                highlights=hls,
                out_path=out_dir / fname,
            )

    # Cross-page stitch for TPSV-109-台上-2488 (Page 8 bottom -> Page 9 top)
    with pymupdf.open(pdf_file) as doc:
        highlight_cross_page_region(
            doc,
            page1_num=8,
            p1_start_anchor="又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題",
            p1_end_anchor="非在當然使袋",
            page2_num=9,
            p2_start_anchor="地所有人得以最大利益使用土地",
            p2_end_anchor="（最高法院109年度台上字第2488號民事判決意旨參照）。",
            block_stance="aligned",
            reason_label="2",
            highlights_p1=[
                (
                    "又按鄰地通行權之功能在解決與公路無適宜聯絡袋地之基本通行問題，非在當然使袋",
                    "aligned",
                )
            ],
            highlights_p2=[
                (
                    "應秉持周圍地損害最少原則，斟酌袋地之位置、地勢、面積、用途、社會環境變化等因素，比較衡量袋地及周圍地所有人雙方之利益及損害，綜合判斷可供通行之處所及方法，始符袋地通行權之本旨（最高法院109年度台上字第2488號民事判決意旨參照）。",
                    "aligned",
                )
            ],
            out_path=out_dir / build_screenshot_filename("TPSV-109-台上-2488", "08-09", 1),
        )
