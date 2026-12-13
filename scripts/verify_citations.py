#!/usr/bin/env python3
"""
LexCite Citation Verification Pipeline (Citation_Verify_Rules.md)

Implements Steps 1-5 of Citation_Verify_Rules.md:
  - Step 1 (1-1..1-4): Extract quote before citation parenthesis, split parallel citations.
  - Step 2 (2-1..2-3): Retrieve cited judgment full text (provider -> local cases -> FJUD/JDoc).
  - Step 3 (3-1..3-4): Split quote into clauses, multi-fragment search in cited text -> fidelity.
  - Step 4 (4-1..4-7): Top-to-bottom attribution rules (4-1..4-4, 4-6 經核 boundary, 4-7 weakest).
  - Step 5 (5-1..5-2): Plan B merge (partial-first + secondary badge; NEVER default to aligned).
"""

from __future__ import annotations

import json
import pathlib
import re
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CASES_DIR = REPO_ROOT / "src" / "data" / "cases"

FJUD_DATA_URL_TMPL = "https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id={quoted_id}"

# Rule 4-7 strength order: higher value = stronger authority; weakest wins.
ATTRIBUTION_STRENGTH = {
    "sc_own": 3,
    "obiter": 2,
    "lower_affirmed": 1,
    "unknown": 0,
}

# Rule 5-1 Plan B labels
MAIN_LABELS = {
    "aligned": "見解相符",
    "partial": "部分支持",
    "indirect_lower": "原審見解",
    "lower_affirmed": "原審見解（最高法院維持）",
    "not_found": "原文找不到",
    "unverified": "未核對",
}

SECONDARY_LABELS = {
    "lower_affirmed": "原審見解",
    "obiter": "附帶說明",
}


FACT_SUPPORT_LABELS = {
    "supported": "事實相符",
    "partial": "部分相符",
    "not_supported": "事實不符",
    "unverified": "未核對",
}

FACT_SUPPORT_TO_STANCE = {
    "supported": "aligned",
    "partial": "partial",
    "not_supported": "not_found",
    "unverified": "unverified",
}


@dataclass
class VerificationResult:
    citation_type: str = "doctrine"  # procedural | doctrine | fact | record | unknown
    fact_support: str | None = None  # supported | partial | not_supported | unverified (only fact/record)
    fidelity: str | None = "unverified"  # full | partial | not_found | unverified (None for fact/record/procedural)
    attribution: str | None = "unknown"  # sc_own | lower_affirmed | obiter | unknown (None for fact/record/procedural)
    primary_stance: str = "unverified"  # aligned | partial | indirect_lower | lower_affirmed | not_found | unverified
    main_label: str = "未核對"
    secondary_label: str | None = None
    missing_clauses: list[str] = field(default_factory=list)
    omitted_text: str | None = None
    source_location: str = ""
    matched_clauses: list[str] = field(default_factory=list)


def normalize_zh(text: str) -> str:
    """Normalize whitespace and common traditional/simplified variants for robust matching."""
    out = re.sub(r"[\s\u3000]+", "", text or "")
    out = out.replace("台", "臺").replace("(", "（").replace(")", "）")
    return out


# ---------------------------------------------------------------------------
# Step 0: Classify citation type (Rules 0-1..0-5, top-to-bottom)
# ---------------------------------------------------------------------------

def step0_classify_citation_type(
    paragraph: str,
    quote: str = "",
    is_indirect_lower: bool = False,
    is_lower_preamble: bool = False,
) -> str:
    """
    Rules 0-1..0-5 (G4, top-to-bottom, stop on first match):
      0-1: procedural (本案前審)
      0-2: doctrine (見解引用: 意旨參照 / 參照 / 判決意旨 / 判決要旨)
      0-3: fact (事實援引: 經…判決認定/確定/在案/應給付, 有…判決可參/可稽/可佐)
      0-4: record (卷證引用: 筆錄、卷宗、證物、調閱…卷)
      0-5: unknown
    """
    # A Step 1 quote excludes the citation itself. Only attach its adjacent bracket.
    src = (quote or paragraph).strip()
    if quote and paragraph.count(src) == 1:
        tail = paragraph.partition(src)[2]
        bracket = re.match(r"\s*[（(][^（）()。]*[）)]", tail)
        if bracket:
            src += bracket.group()
    src = normalize_zh(src)

    # 0-2 doctrine check first if explicit 意旨參照/參照 is present and NOT lower preamble
    has_doctrine_marker = bool(
        re.search(r"(?:意旨|要旨|見解)?參照[）)]?|依.{0,30}(?:判決|裁定|判例)(?:意旨|要旨)|(?:判決|裁定|判例)(?:意旨|要旨)", src)
    )

    # 0-1 procedural (本案前審)
    if is_indirect_lower or is_lower_preamble:
        if not has_doctrine_marker:
            return "procedural"
    if not has_doctrine_marker and re.search(
        r"第一審判決提起上訴|不服[^。]{0,30}第一審判決|原審(?:判決|為[^。]{0,12}敗訴之判決)|本案前審",
        src,
    ):
        return "procedural"

    # 0-2 doctrine
    if has_doctrine_marker:
        return "doctrine"

    # 0-3 fact (事實援引)
    if re.search(
        r"(?:經|業經)[^。]{0,80}(?:判決|裁定|案件)[^。]{0,40}(?:認定|確定|在案|有罪|無罪|判處|駁回|應給付|應連帶給付|犯[^。]{0,20}罪)"
        r"|(?:判決|裁定)(?:駁回[^。，；]{0,15}上訴|上訴(?:均)?駁回)"
        r"|有[^。]{0,40}(?:判決|裁定)可(?:參|稽|佐)"
        r"|所涉[^。]{0,40}案件[^。]{0,60}(?:判決|裁定)",
        src,
    ):
        return "fact"

    # 0-4 record
    if re.search(r"(?:筆錄|卷宗|證物)[^。]{0,20}(?:判決書|裁定)|調(?:閱|取)[^。]{0,40}卷", src):
        return "record"

    # 0-5 unknown
    return "unknown"


# ---------------------------------------------------------------------------
# Step 1: Split citation quote & handle parallel citations (Rules 1-1..1-4)
# ---------------------------------------------------------------------------

_G1_CONNECTOR_RE = re.compile(r"^(?:惟|但|然|又|且|故|是以|從而|準此|申言之|此際)")


def step1_extract_quote(paragraph: str, citation_match_start: int) -> str:
    """
    Rule 1-1 / 1-2 (G1) / 1-3:
    Given a paragraph and the character offset where a citation (or its enclosing parenthesis)
    starts, extract the quote by scanning backward to the previous '。' or paragraph start.
    If the extracted sentence starts with a connector (惟/但/然/又/且/故/是以/從而/準此/申言之/此際),
    extend backward sentence-by-sentence until paragraph start, another citation parenthesis,
    or a sentence not starting with a connector.
    Each parallel citation in the same parenthesis gets its own independent verification call.
    """
    # If citation is inside parentheses e.g. （最高法院...、...意旨參照）, walk back to the '('
    left_paren = max(paragraph.rfind("（", 0, citation_match_start + 1), paragraph.rfind("(", 0, citation_match_start + 1))
    right_paren = max(paragraph.rfind("）", 0, citation_match_start + 1), paragraph.rfind(")", 0, citation_match_start + 1))
    anchor = left_paren if left_paren > right_paren else citation_match_start

    prev_period = paragraph.rfind("。", 0, anchor)
    start = prev_period + 1 if prev_period != -1 else 0
    # A previous citation in the same sentence ends the current lookback (G1).
    previous = list(re.finditer(r"[（(][^（）()。]*參照[）)]", paragraph[start:anchor]))
    if previous:
        start += previous[-1].end()
        return paragraph[start:anchor].strip()
    quote = paragraph[start:anchor].strip()

    # Rule 1-2 (G1): backward extension for connector-led sentences
    while start > 0 and _G1_CONNECTOR_RE.match(quote):
        prev2 = paragraph.rfind("。", 0, start - 1)
        cand_start = prev2 + 1 if prev2 != -1 else 0
        # Stop if crossing another citation parenthesis in the preceding sentence
        preceding = paragraph[cand_start:start]
        if re.search(r"(?:參照|可資參照|足資參照|意旨)?[）)]", preceding):
            break
        start = cand_start
        quote = paragraph[start:anchor].strip()

    return quote


# ---------------------------------------------------------------------------
# Step 2: Retrieve cited judgment full text (Rules 2-1..2-3)
# ---------------------------------------------------------------------------

def step2_fetch_cited_fulltext(
    case_id: str,
    fjud_id: str | None = None,
    fulltext_provider: Callable[[str, str | None], str | None] | None = None,
    cases_dir: pathlib.Path = CASES_DIR,
) -> str | None:
    """
    Retrieve the cited judgment's full text using priority order:
      1. Caller-supplied `fulltext_provider(case_id, fjud_id)` (e.g. DuckDB/Parquet, .rar, test fixtures)
      2. Local `src/data/cases/*.json` (if cached locally)
      3. Judicial Yuan FJUD / JDoc API (when `fjud_id` is known and reachable)
    Returns None if full text cannot be obtained (Step 5 Rule 5-2 -> 'unverified').
    """
    if fulltext_provider is not None:
        txt = fulltext_provider(case_id, fjud_id)
        if txt:
            return txt

    if fjud_id and cases_dir.is_dir():
        slug_prefix = fjud_id.replace(",", "-")
        candidates = [cases_dir / f"{slug_prefix}.json"]
        if not candidates[0].is_file():
            candidates = sorted(cases_dir.glob(f"{slug_prefix}-*.json"))
        for candidate in candidates:
            if candidate.is_file():
                try:
                    data = json.loads(candidate.read_text(encoding="utf-8"))
                    if data.get("jfull"):
                        return data["jfull"]
                except Exception:
                    pass

    return None


def build_fjud_direct_url(fjud_id: str) -> str:
    """Rule 2-1: Construct exact Judicial Yuan FJUD URL."""
    quoted = urllib.parse.quote(fjud_id.strip(), safe=",")
    return FJUD_DATA_URL_TMPL.format(quoted_id=quoted)


# ---------------------------------------------------------------------------
# Step 3: Check quote fidelity in cited judgment (Rules 3-1..3-4)
# ---------------------------------------------------------------------------

_CONNECTOR_PREFIX_RE = re.compile(r"^(?:又按|復按|末按|惟按|次按|再按|按|且|並|又|惟|然|則|是|故|而|經核)")
_CONCLUSION_PREFIX_RE = re.compile(r"^(?:故|是以|從而|準此|申言之)")


def split_clauses_with_meta(quote: str) -> list[tuple[str, bool]]:
    """
    Rule 3-1 & 3-5①: Split quote into independent propositions by '。', '；',
    and major comma-delimited propositions when long.
    Returns list of (clause_text, is_conclusion_prefix).
    """
    raw_parts = [p.strip() for p in re.split(r"[。；]+", quote or "") if p.strip()]
    clauses: list[tuple[str, bool]] = []
    for part in raw_parts:
        is_conc_part = bool(_CONCLUSION_PREFIX_RE.match(part))
        # Strip leading rhetorical connectors that belong to the citing court
        cleaned = _CONNECTOR_PREFIX_RE.sub("", part).strip(" ，、：:")
        if len(cleaned) < 6:
            continue
        # If a single sentence contains multiple distinct comma clauses (> 45 chars),
        # split on '，' only at strong clause boundaries so partial omissions are caught accurately.
        sub_parts = [s.strip() for s in cleaned.split("，") if len(s.strip()) >= 6]
        if len(cleaned) > 45 and len(sub_parts) >= 2:
            # Group short adjacent fragments (< 14 chars) with the next fragment
            buf = ""
            buf_conc = is_conc_part
            for idx_sp, sp in enumerate(sub_parts):
                sp_conc = (idx_sp == 0 and is_conc_part) or bool(_CONCLUSION_PREFIX_RE.match(sp))
                sp_clean = _CONNECTOR_PREFIX_RE.sub("", sp).strip()
                if not sp_clean:
                    continue
                if not buf:
                    buf = sp_clean
                    buf_conc = sp_conc
                else:
                    buf = f"{buf}，{sp_clean}"
                if len(buf) >= 16:
                    clauses.append((buf, buf_conc))
                    buf = ""
                    buf_conc = False
            if buf:
                if clauses and len(buf) < 12:
                    prev_txt, prev_conc = clauses[-1]
                    clauses[-1] = (f"{prev_txt}，{buf}", prev_conc)
                else:
                    clauses.append((buf, buf_conc))
        else:
            clauses.append((cleaned, is_conc_part))
    return clauses


def split_clauses(quote: str) -> list[str]:
    return [c for c, _ in split_clauses_with_meta(quote)]


def _find_clause_in_text(clause: str, norm_full: str) -> tuple[int, int, str | None] | None:
    """
    Rule 3-2 & 3-4: Search a single clause using multiple overlapping fragments.
    Returns (start_pos, end_pos, omitted_note) in `norm_full`, or None if not found.
    """
    norm_c = normalize_zh(clause)
    if len(norm_c) < 6:
        return None

    # Strip parenthetical examples in clause if any, e.g. （如……）
    norm_c_no_paren = re.sub(r"（[^）]{1,40}）", "", norm_c)

    # 1. Direct exact or no-paren match
    for cand in (norm_c, norm_c_no_paren):
        if len(cand) >= 6:
            idx = norm_full.find(cand)
            if idx != -1:
                return (idx, idx + len(cand), None)

    # Match contrasting clauses across copula variants (為／係). Keep negation.
    contrast = re.search(r"(非[^，。]{3,16})，(?:而)?[為係]([^，。]{4,16})(?:，|$)", norm_c)
    if contrast:
        left, right = map(re.escape, contrast.groups())
        hit = re.search(left + r"，(?:而)?[為係]" + right, norm_full)
        if hit:
            return hit.start(), hit.end(), None

    # 2. Multi-fragment search (Rule 3-2): probe 3+ overlapping windows of 6-10 chars
    probe_src = norm_c_no_paren if len(norm_c_no_paren) >= 10 else norm_c
    win = min(10, max(6, len(probe_src) // 3))
    if len(probe_src) <= win:
        return None

    step = max(3, (len(probe_src) - win) // 4)
    positions = list(range(0, len(probe_src) - win + 1, step))
    if positions[-1] != len(probe_src) - win:
        positions.append(len(probe_src) - win)
    anchors = []
    for pos in positions:
        frag = probe_src[pos : pos + win]
        hit = norm_full.find(frag)
        if hit != -1:
            anchors.append((pos, hit))

    # Overlapping probes must cover at least ten distinct characters. Otherwise
    # one short common phrase can wrongly determine the speaker (e.g. 107台上1445).
    min_shift = max(1, 10 - win)
    if (
        len(anchors) >= 2
        and anchors[-1][1] - anchors[0][1] >= min_shift
        and anchors[-1][0] - anchors[0][0] >= min_shift
    ):
        first_hit = anchors[0][1]
        last_hit = anchors[-1][1] + win
        if 0 < last_hit - first_hit <= max(350, len(probe_src) * 3):
            omitted = None
            sent_end = norm_full.find("。", last_hit)
            scan_end = min(len(norm_full), sent_end if sent_end != -1 and sent_end - last_hit <= 120 else last_hit + 80)
            span_text = norm_full[first_hit:scan_end]
            # Rule 3-4: detect parenthetical examples present in original but omitted by citing court
            for m_paren in re.finditer(r"（([^）]{2,80})）", span_text):
                if m_paren.group(1) not in probe_src:
                    omitted = f"原文括號例示：{m_paren.group(0)}"
                    break
            return (first_hit, last_hit, omitted)

    return None


def step3_check_fidelity(
    quote: str,
    cited_fulltext: str,
    is_parallel: bool = False,
) -> tuple[str, list[str], str | None, list[tuple[int, int, str]]]:
    """
    Rule 3-1..3-5 (G2):
    Returns (fidelity, missing_clauses, omitted_text, matched_spans).
    `matched_spans` is a list of (norm_start, norm_end, clause_text).
    """
    clauses_meta = split_clauses_with_meta(quote)
    if not clauses_meta:
        return "not_found", [], None, []

    # Rule 3-5①: Conclusion clause = clause starting with 故/是以/從而/準此/申言之, or last clause.
    has_explicit_conc = any(is_c for _, is_c in clauses_meta)
    conc_flags = [is_c for _, is_c in clauses_meta] if has_explicit_conc else [i == len(clauses_meta) - 1 for i in range(len(clauses_meta))]

    norm_full = normalize_zh(cited_fulltext)
    matched_spans: list[tuple[int, int, str]] = []
    missing_clauses: list[str] = []
    omitted_notes: list[str] = []
    matched_conclusion = False

    for (clause, _), is_conc in zip(clauses_meta, conc_flags):
        res = _find_clause_in_text(clause, norm_full)
        if res is not None:
            s, e, omitted = res
            matched_spans.append((s, e, clause))
            if is_conc:
                matched_conclusion = True
            if omitted:
                omitted_notes.append(omitted)
        else:
            missing_clauses.append(clause)

    if not matched_spans:
        return "not_found", [c for c, _ in clauses_meta], None, []

    if is_parallel and missing_clauses and matched_conclusion:
        # Rule 3-5②: Parallel citation matching the conclusion clause -> 'full', note missing supported by parallel cases
        omitted_notes.append("由並列他案支持")
        omitted_text = "；".join(dict.fromkeys(omitted_notes)) if omitted_notes else None
        return "full", missing_clauses, omitted_text, matched_spans

    omitted_text = "；".join(dict.fromkeys(omitted_notes)) if omitted_notes else None
    if not missing_clauses:
        return "full", [], omitted_text, matched_spans
    return "partial", missing_clauses, omitted_text, matched_spans


# ---------------------------------------------------------------------------
# Step 4: Determine attribution in cited judgment (Rules 4-1..4-7)
# ---------------------------------------------------------------------------

def _detect_source_location(norm_full: str, pos: int) -> str:
    """Find nearest section heading before `pos` in normalized cited fulltext."""
    prefix = norm_full[max(0, pos - 2500) : pos]
    headings = re.findall(
        r"(?:[一二三四五六七八九十]+、[\u4e00-\u9fff（）()0-9]{2,25}|[（(][一二三四五六七八九十]+[）)][\u4e00-\u9fff]{2,20}|本院之判斷|本院廢棄原審判決之理由|得心證之理由|理由)",
        prefix,
    )
    return headings[-1] if headings else "內文段落"


def _classify_span_attribution(norm_full: str, start: int, end: int) -> str:
    """
    Rules 4-1..4-6 (top-to-bottom, stop on first match):
      4-1: Between '原審以：'/'原審係以：' and '為其心證之所由得'/'為其判斷之基礎',
           OR before '經核於法並無違誤'/'經核於法洵無違背' (Rule 4-6).
      4-2: After procedural dismissal ('上訴不合法'/'裁定駁回') in a '末查'/'另' + '附此敘明' block.
      4-3: Under '本院之判斷' or '本院廢棄原審判決之理由' or '得心證之理由'.
      4-4: After lower-court reasoning ends, sentence starting with '按' (regardless of 經核 position).
      4-5: Otherwise 'unknown'.
    """
    win_before = norm_full[max(0, start - 5000) : start]
    win_after = norm_full[end : min(len(norm_full), end + 2500)]
    near_before = norm_full[max(0, start - 200) : start]
    near_after = norm_full[end : min(len(norm_full), end + 250)]

    # Rule 4-1: Sandwiched in 原審以...為其判斷之基礎 / 為其心證之所由得
    # Also catch '原審……。又……為其判斷之基礎' when '為其判斷之基礎' appears in win_after before any 按/本院.
    m_open = list(re.finditer(r"原審(?:係)?以[：:]?", win_before))
    m_close = list(re.finditer(r"為其心證之所由得|為其判斷之基礎|為其主要論據", win_before))
    last_open = m_open[-1].start() if m_open else -1
    last_close = m_close[-1].start() if m_close else -1
    if last_open > last_close:
        if re.search(r"為其心證之所由得|為其判斷之基礎|為其主要論據", win_after):
            return "lower_affirmed"
    m_after_close = re.search(r"為其心證之所由得|為其判斷之基礎|為其主要論據", win_after)
    if m_after_close:
        before_close_seg = win_after[: m_after_close.start()]
        if not re.search(r"(?:^|。)(?:[一二三四五六七八九十]+、)?(?:按|惟按|本院)", before_close_seg):
            if re.search(r"原審", win_before[max(last_close, 0) :]):
                return "lower_affirmed"

    # Rule 4-2: Obiter after procedural dismissal ('末查'/'另' ... '附此敘明')
    dismiss_hits = list(re.finditer(r"上訴(?:自)?非合法|上訴為不合法|應認其上訴為不合法|裁定駁回", win_before))
    if dismiss_hits:
        after_dismiss = win_before[dismiss_hits[-1].end() :]
        if re.search(r"末查|另查|另按", after_dismiss) or re.search(r"附此敘明|併此敘明", near_after):
            return "obiter"

    # Rule 4-3: Under 本院之判斷 / 本院判斷 / 本院廢棄原審判決之理由 / 得心證之理由
    if re.search(r"本院(?:之)?判斷|本院廢棄原審判決之理由|本院廢棄發回之理由|得心證之理由", win_before):
        return "sc_own"

    # Rule 4-4 (G3, tightened per Item 15): After lower-court reasoning ends, sentence or paragraph
    # starting with '按' (allows optional section numbering like '四、按'), as well as subsequent
    # sentences in the same '按' paragraph (e.g. '又'/'再'/'且'/'復'/'另') until '原審', '經核',
    # or the next top-level section heading. '上訴論旨' before '按' does not exclude it,
    # BUT a '又' sentence inside an active '上訴論旨略以' block is NOT sc_own.
    _NUM_PREFIX = r"(?:[一二三四五六七八九十]+、|[（(][一二三四五六七八九十0-9]+[）)]|[0-9]+[、.])?"
    last_period = norm_full.rfind("。", 0, start)
    sent_head = norm_full[last_period + 1 : min(len(norm_full), last_period + 12)]
    if re.match(rf"^{_NUM_PREFIX}(?:按|又按|復按|再按|末按|惟按|復查)", sent_head):
        return "sc_own"
    if last_open <= last_close:
        after_lower = win_before[max(last_close, 0) :]
        # Check if currently inside an 上訴論旨/上訴意旨 block without a subsequent 按/惟按/numbered SC section
        m_appeal = list(re.finditer(r"上訴(?:意旨|論旨)略以[：:]?", after_lower))
        m_sc_turn = list(re.finditer(rf"(?:^|。){_NUM_PREFIX}(?:按|又按|復按|再按|惟按)|。(?:[五六七八九十]+、)(?!上訴)", after_lower))
        in_appeal_block = bool(m_appeal) and (not m_sc_turn or m_appeal[-1].start() > m_sc_turn[-1].start())

        if not in_appeal_block:
            # Top-level numbered '六、又...' or '又' inside a numbered SC reasoning section (not 上訴論旨)
            if re.match(r"^[一二三四五六七八九十]+、又", sent_head):
                return "sc_own"
            if re.match(r"^又", sent_head) and m_sc_turn:
                return "sc_own"
            an_matches = list(re.finditer(rf"(?:^|。){_NUM_PREFIX}(?:按|又按|復按|再按|惟按)", after_lower))
            if an_matches:
                since_an = after_lower[an_matches[-1].end() :]
                next_section_re = r"。(?:[一二三四五六七八九十]+、)"
                if not re.search(r"原審(?:係)?以|原判決(?:說明|認定|謂)|經核于|經核於|據上論結", since_an) and not re.search(
                    next_section_re, since_an
                ):
                    return "sc_own"

    # Rule 4-5
    return "unknown"


def step4_judge_attribution(
    cited_fulltext: str,
    matched_spans: list[tuple[int, int, str]],
) -> tuple[str, str]:
    """
    Rules 4-1..4-7:
    Returns (attribution, source_location).
    When clauses fall in different blocks, picks the weakest (Rule 4-7):
      sc_own > obiter > lower_affirmed (> unknown).
    """
    if not matched_spans:
        return "unknown", ""

    norm_full = normalize_zh(cited_fulltext)
    attrs: list[str] = []
    locs: list[str] = []
    for s, e, _ in matched_spans:
        attrs.append(_classify_span_attribution(norm_full, s, e))
        locs.append(_detect_source_location(norm_full, s))

    # Rule 4-7: weakest among classified attributions
    weakest = min(attrs, key=lambda a: ATTRIBUTION_STRENGTH.get(a, 0))
    loc_summary = "；".join(dict.fromkeys(locs))
    return weakest, loc_summary


# ---------------------------------------------------------------------------
# Step 5: Merge into final labels (Plan B, Rules 5-1 & 5-2)
# ---------------------------------------------------------------------------

def step5_merge_stance(
    fidelity: str,
    attribution: str,
    is_indirect_lower: bool = False,
) -> tuple[str, str, str | None]:
    """
    Rule 5-1 (Plan B) & Rule 5-2 (NEVER default to aligned):
    Returns (primary_stance, main_label, secondary_label).
    """
    if fidelity == "unverified":
        return "unverified", MAIN_LABELS["unverified"], None
    if fidelity == "not_found":
        return "not_found", MAIN_LABELS["not_found"], None

    if fidelity == "partial":
        sec = SECONDARY_LABELS.get(attribution)
        return "partial", MAIN_LABELS["partial"], sec

    # fidelity == "full"
    if attribution == "lower_affirmed":
        return "lower_affirmed", MAIN_LABELS["lower_affirmed"], None
    if attribution == "obiter":
        return "aligned", "相符", SECONDARY_LABELS["obiter"]
    if attribution == "sc_own":
        if is_indirect_lower:
            return "indirect_lower", MAIN_LABELS["indirect_lower"], None
        return "aligned", MAIN_LABELS["aligned"], None

    # attribution == "unknown" even though fidelity == "full": do NOT default to aligned (Rule 5-2)
    return "unverified", MAIN_LABELS["unverified"], None


# ---------------------------------------------------------------------------
# Step F: Fact & Record Citation Verification (Rules F-1..F-4)
# ---------------------------------------------------------------------------

_DOCKET = re.compile(r"(\d{2,3})年度?([\u4e00-\u9fff]{1,8})字第(\d+)號")
_ABUSE_DEATH = r"凌虐(?:兒童)?(?:而妨害自由|妨害身心發展)?致(?:人於)?死"
_NEGLIGENCE_DEATH = r"過失致(?:人於)?死"


def _fact_quote_for_case(quote: str, case_id: str) -> str:
    """Keep common facts and the result of this docket, including shared predicates."""
    key = _DOCKET.search(normalize_zh(case_id)) or re.search(
        r"(\d{2,3})[-,]([^-，,]+)[-,](\d+)(?:[-,]|$)", normalize_zh(case_id)
    )
    refs = [m for m in _DOCKET.finditer(quote) if not m[2].endswith("偵")]
    if not refs:
        return quote
    indices = [i for i, ref in enumerate(refs) if key and ref.groups() == key.groups()]
    if not indices:
        # Without a unique target, never mix results from different cases.
        return "" if len(refs) > 1 else quote

    # A parenthetical citation ends before the narrative resumes.
    end = len(quote)
    first = refs[0].start()
    if quote.rfind("（", 0, first) > quote.rfind("）", 0, first):
        close = quote.find("）", refs[indices[-1]].end())
        if close >= 0:
            end = close + 1
    refs = [ref for ref in refs if ref.start() < end]
    if len(refs) == 1:
        return quote[:end]

    # A、B判決有罪 and A及B判決在案 share a result. A判處…，經B駁回 does not.
    groups = []
    for i, ref in enumerate(refs):
        gap = quote[refs[i - 1].end():ref.start()] if i else ""
        if i and re.fullmatch(r"(?:、|及|暨|與|及經)(?:[^，。；、]{0,18}法院|本院|原法院)?(?:以)?", gap):
            groups[-1].append(i)
        else:
            groups.append([i])
    parts = [quote[:first]]
    for j, group in enumerate(groups):
        stop = refs[groups[j + 1][0]].start() if j + 1 < len(groups) else end
        segment = quote[refs[group[-1]].end():stop]
        if any(i in indices for i in group):
            parts.append(segment)
        elif "審理中" in segment and not re.search(r"判決|裁定|判處", segment):
            # A confession during trial can precede the actual joint citation.
            parts.append(segment)
    return "，".join(parts)


_APPEAL_REJECTED = re.compile(r"上訴(?:均)?駁回|駁回[^。，；]{0,15}上訴")
_REVERSAL = re.compile(r"原判決([^。；]{0,45}?)(?:撤銷|廢棄)")
_PERSON_CODE = re.compile(
    r"(?<!證人)(?<!鑑定人)(?:[甲乙丙丁戊己庚辛壬癸][○＊*●]{2}"
    r"|(?<![Ａ-ＺA-Z０-９0-9])[Ａ-ＺA-Z][０-９0-9]{2}(?![０-９0-9]))"
)
_ROLE_ALIAS = re.compile(
    r"(?:給付|支付|賠償)(?:被上訴人|上訴人|原告|被告|聲請人|相對人)(?=新臺幣|金額|[0-9，。]|$)"
    r"|(?:被上訴人|上訴人|原告|被告|相對人)(?=應(?:連帶)?給付|犯|無罪|有罪)"
)
_NAME_NOTE = "被引裁判以代號呈現，姓名未核對"
_EXPLICIT_OFFENCE = re.compile(r"犯(?:共同犯|幫助犯)?([^。；，、（）罪]{1,36}罪)")


def _offence_cores(text: str) -> set[str]:
    """Compare the substantive charge, without complicity wording or death variants."""
    text = re.sub(_ABUSE_DEATH, "凌虐致死", text)
    text = re.sub(_NEGLIGENCE_DEATH, "過失致死", text)
    cores = set(re.findall(
        r"凌虐致死|過失致死|(?:詐欺取財|洗錢|竊盜|侵占|過失傷害|重傷害|傷害|殺人|偽造文書)(?=罪)", text
    ))
    for match in _EXPLICIT_OFFENCE.finditer(text):
        name = match[1][:-1]
        if not any(name.endswith(core) for core in cores):
            cores.add(re.sub(r"^(?:共同|幫助|教唆|加重)+", "", name))
    return cores


def _uses_anonymous_subject(quote: str, order: str, target: str) -> bool:
    """Only waive a missing name when a relevant subject is anonymised (F-2)."""
    if _ROLE_ALIAS.search(order) or _PERSON_CODE.search(order):
        return True
    # An unrelated coded witness must not excuse a named defendant mismatch.
    if re.search(r"犯[^。；，]{1,36}罪|判處|有罪|無罪", quote) and re.search(
        r"犯[^。；，]{1,36}罪|無罪", order
    ):
        return False
    return any(
        _PERSON_CODE.search(sentence) or _ROLE_ALIAS.search(sentence)
        for sentence in re.split(r"[。；]", target)
        if re.search(r"犯|給付|詐騙|貸款|被害人|取得|交付", sentence)
    )


def _appeal_reversal(quote: str, order: str) -> str | None:
    if not _APPEAL_REJECTED.search(quote):
        return None
    reversal = _REVERSAL.search(order)
    if not reversal:
        return None
    if re.search(r"部分|關於|其餘|除.+外|一部", reversal[1]) or _APPEAL_REJECTED.search(order):
        return "partial"
    if re.fullmatch(r"(?:均|全部|悉予|予以|應予|均予|，|俱|均應)*", reversal[1]):
        return "full"
    return None


_FACT_CHARGE_PATTERNS = [
    r"三人以上共同犯?詐欺取財罪",
    r"幫助犯?詐欺取財罪",
    r"詐欺取財罪",
    r"一般洗錢罪",
    r"洗錢罪",
    _NEGLIGENCE_DEATH,
    _ABUSE_DEATH + r"|凌虐",
    r"偽造文書",
    r"無期徒刑",
    r"有期徒刑(?:[零〇一二三四五六七八九十壹貳參肆伍陸柒捌玖拾兩百\d]+年)?(?:[零〇一二三四五六七八九十壹貳參肆伍陸柒捌玖拾兩百\d]+月)?",
    r"應連帶給付",
    r"應給付",
    r"竊盜罪|侵占罪|過失傷害罪|重傷害罪|傷害罪|殺人罪",
    r"有罪",
    r"無罪",
    r"駁回",
]


def _extract_fact_elements(quote: str) -> list[tuple[str, str]]:
    """
    Rule F-1: Extract verifiable fact elements from a fact/record quote.
    Returns list of (display_label, regex_pattern_for_norm_text).
    """
    elements: list[tuple[str, str]] = []
    seen_labels: set[str] = set()

    # 1. Masked person names
    for m in re.finditer(r"([\u4e00-\u9fff])[○＊\*●]([\u4e00-\u9fff])", quote):
        lbl = m.group(0)
        if lbl not in seen_labels:
            seen_labels.add(lbl)
            s, g = m.group(1), m.group(2)
            elements.append((lbl, rf"{s}[○＊\*●\u4e00-\u9fff]{{1,2}}{g}"))

    # 2. Charges, claims, outcomes
    for pat in _FACT_CHARGE_PATTERNS:
        m = re.search(pat, quote)
        if m:
            lbl = m.group(0)
            if any(previous.endswith(lbl) for previous in seen_labels):
                continue
            if lbl not in seen_labels:
                seen_labels.add(lbl)
                if re.fullmatch(_ABUSE_DEATH, lbl):
                    elements.append((lbl, _ABUSE_DEATH))
                    continue
                if re.fullmatch(_NEGLIGENCE_DEATH, lbl):
                    elements.append((lbl, _NEGLIGENCE_DEATH))
                    continue
                # Normalize '犯詐欺取財罪' vs '詐欺取財'
                core = lbl.replace("三人以上共同犯", "三人以上共同").replace("幫助犯", "幫助")
                elements.append((lbl, re.escape(core).replace("三人以上共同", "三人以上共同犯?")))

    # Explicit offences outside the common patterns still need positive support.
    for match in _EXPLICIT_OFFENCE.finditer(quote):
        label = match[1]
        if not any(seen in label or label in seen for seen in seen_labels):
            elements.append((label, re.escape(label)))
            seen_labels.add(label)

    # 3. Amounts (e.g. 312萬元, 300元)
    for m in re.finditer(r"(\d+(?:,\d{3})*)\s*(萬?元)", quote):
        num_raw = m.group(1).replace(",", "")
        unit = m.group(2)
        lbl = f"{num_raw}{unit}"
        if lbl not in seen_labels:
            seen_labels.add(lbl)
            if unit == "萬元":
                full_num = f"{int(num_raw) * 10000:,}"
                elements.append((lbl, rf"(?:{num_raw}萬元|{re.escape(full_num)}元|{int(num_raw)*10000}元)"))
            else:
                elements.append((lbl, rf"{num_raw}元"))

    return elements


def _fact_sections(text: str) -> tuple[str, str]:
    """Separate the disposition and retain findings only (F-2)."""
    norm = normalize_zh(text)
    # Do not let attachments, party submissions or appeal instructions supply facts.
    norm = re.split(r"如不服本判決|以上正本|附件[：:]|附錄本案|附錄論罪", norm, 1)[0]
    disposition = re.search(r"主文[：:]?", norm)
    if disposition:
        norm = "主文" + norm[disposition.end():]
    headings = re.compile(
        r"主文|事實及理由|犯罪事實|事實與理由|(?<!犯罪)事實(?=[：:一二三壹貳])|理由[：:]?"
        r"|上訴意旨|公訴意旨|起訴意旨|起訴書(?:所載|記載|略以|[：:])?|聲請簡易判決處刑意旨"
        r"|(?:原告|被告|被上訴人|上訴人|辯護人|檢察官)(?:則以|主張|辯稱|抗辯|略以)"
        r"|本院(?:認為|之判斷|判斷|查明)|經查|查明如下|(?<=、)新舊法比較[：:]"
    )
    parts = headings.split(norm)
    mode = None
    orders, findings = [], []
    for match, body in zip(headings.finditer(norm), parts[1:]):
        key = match.group()
        if key == "主文" and mode is None:
            mode = "order"
        elif key.startswith(("上訴意旨", "公訴", "起訴", "聲請", "原告", "被告", "上訴人", "被上訴人", "辯護人", "檢察官")):
            mode = "exclude"
        elif key.startswith(("本院", "經查", "查明", "新舊法比較")):
            mode = "finding"
        elif mode != "exclude" and key.startswith(("犯罪事實", "事實", "理由")):
            mode = "finding"
        if mode == "order":
            orders.append(body)
        elif mode == "finding":
            findings.append(body)
    return "。".join(orders), "。".join(orders + findings)


def _individual_order(quote: str, order: str) -> str:
    # A co-defendant's conviction cannot override this person's acquittal.
    people = [pattern for label, pattern in _extract_fact_elements(quote)
              if re.search(r"[○＊*●]", label)]
    if len(people) == 1 and re.search(r"無罪|犯[^。，；]{1,40}罪|(?:無|有)期徒刑", order):
        individual = [part for part in re.split(r"[。；]", order) if re.search(people[0], part)]
        if individual:
            order = "。".join(individual)
    return order


def _outcome_conflict(quote: str, order: str) -> bool:
    # An appeal dismissal or a residual dismissal alone does not negate an award.
    conviction = r"有罪|犯[^。，；]{1,24}罪|處(?:有期徒刑|無期徒刑|拘役|罰金)"
    payment = r"應(?:連帶)?給付"
    rejection = r"原告之訴(?:及假執行之聲請)?(?:均)?駁回|駁回原告之訴|^駁回[。]?$"
    alleged = _offence_cores(quote)
    decided = _offence_cores(order)
    if alleged and decided and alleged.isdisjoint(decided):
        return True
    if "無罪" in order and not re.search(conviction, order) and re.search(r"判處|[無有]期徒刑", quote):
        return True
    for positive, negative in ((conviction, "無罪"), (payment, rejection)):
        pos, neg = re.search(positive, order), re.search(negative, order)
        if neg and not pos and re.search(positive, quote):
            return True
        if pos and not neg and re.search(negative, quote):
            return True
    return False


def _fact_match(label: str, pattern: str, order: str, target: str, quote: str) -> bool:
    """Check outcomes in the disposition, not incidental words in the reasons."""
    if label == "有罪":
        if re.search(r"有罪|犯[^。，；]{1,40}罪[，、]?(?:各|均)?處(?:有期徒刑|無期徒刑|死刑|拘役|罰金)", order):
            return True
        # An appeal dismissal alone says nothing about the result below.
        return bool(
            re.search(r"上訴(?:均)?駁回", order)
            and re.search(r"原判決[^。]{0,70}認被告[^。]{0,30}犯[^。]{1,120}罪[^。]{0,180}(?:從一重論以|處有期徒刑|處無期徒刑)", target)
        )
    if label == "駁回":
        if _APPEAL_REJECTED.search(quote):
            return bool(_APPEAL_REJECTED.search(order))
        if "之訴" in quote:
            return bool(re.search(r"之訴[^。；]{0,15}駁回|駁回[^。；]{0,15}之訴", order))
        return "駁回" in order
    if label in ("無罪", "無期徒刑") or label.startswith("有期徒刑"):
        return bool(re.search(pattern, order))
    return bool(re.search(pattern, target))


def stepF_verify_fact_support(
    quote: str,
    cited_fulltext: str,
    *,
    appeal_pending: bool | None = None,
    is_record: bool = False,
    case_id: str = "",
) -> tuple[str, list[str], str | None, str]:
    """F-1..F-4. Only a verified pending appeal can downgrade finality."""
    quote = normalize_zh(quote)
    if not is_record:
        quote = _fact_quote_for_case(quote, case_id)
    order, target = ("", normalize_zh(cited_fulltext)) if is_record else _fact_sections(cited_fulltext)
    # The reversal may be in its own sentence, before the named person's disposition.
    reversal = _appeal_reversal(quote, order)
    if order and not _APPEAL_REJECTED.search(quote):
        order = _individual_order(quote, order)
    conflict = reversal == "full" or (bool(order) and _outcome_conflict(quote, order))
    elements = _extract_fact_elements(quote)
    claims_final = re.search(r"(?:判決|裁定)[^。；，]{0,60}(?<!未)確定|已確定", quote)
    if (not elements or not target) and not conflict:
        return "unverified", [], "確定與否未查證" if claims_final else None, ""

    target = target.replace("幫助犯", "幫助")
    notes = []
    missing = []
    checked = 0
    coded = not is_record and _uses_anonymous_subject(quote, order, target)
    partial_reversal = reversal == "partial"
    for label, pattern in elements:
        matched = re.search(pattern, target) if is_record else _fact_match(label, pattern, order, target, quote)
        if not matched and coded and re.fullmatch(r".[○＊*●].", label):
            # Do not map codes to names by their position in the party list.
            if _NAME_NOTE not in notes:
                notes.append(_NAME_NOTE)
            continue
        checked += 1
        if not matched or (label == "駁回" and partial_reversal):
            missing.append(label)
    if conflict:
        return "not_supported", [], "；".join(["主文結果與引文相反", *notes]), "主文"
    if not checked:
        status = "unverified"
    elif partial_reversal:
        status = "partial"
        notes.append("原判決僅一部撤銷，無法確認全部上訴均遭駁回")
    elif len(missing) == checked:
        status = "not_supported"
    else:
        status = "partial" if missing else "supported"
    if claims_final:
        if appeal_pending is True:
            notes.append("引文稱確定，已查證仍在上訴中")
            if status == "supported":
                status = "partial"
        else:
            notes.append("確定與否未查證")
    note = "；".join(notes) or None
    return status, missing, note, "卷證" if is_record else "主文／事實及理由"


# ---------------------------------------------------------------------------
# End-to-end verification entry point
# ---------------------------------------------------------------------------

def _has_local_upper_judgment(case_id: str, fjud_id: str | None, cases_dir: pathlib.Path) -> bool:
    """A linked appellate judgment establishes review, not a pending appeal."""
    for path in cases_dir.glob("*.json"):
        judgment = json.loads(path.read_text(encoding="utf-8"))
        for ref in judgment.get("citations", []):
            if ref.get("primaryStance") != "indirect_lower" and ref.get("citationType") != "procedural":
                continue
            query = urllib.parse.urlsplit(ref.get("fjudUrl") or "").query
            jid = ref.get("fjudId") or urllib.parse.parse_qs(query).get("id", [None])[0]
            if fjud_id and jid:
                if fjud_id != jid:
                    continue
            elif not case_id or ref.get("id") != case_id:
                continue
            if any("提起上訴" in occ.get("excerpt", "") for occ in ref.get("occurrences", [])):
                return True
    return False


def verify_citation(
    quote: str,
    case_id: str,
    fjud_id: str | None = None,
    cited_fulltext: str | None = None,
    fulltext_provider: Callable[[str, str | None], str | None] | None = None,
    is_indirect_lower: bool = False,
    is_parallel: bool = False,
    citation_type: str | None = None,
    paragraph: str = "",
    appeal_pending: bool | None = None,
    record_text: str | None = None,
) -> VerificationResult:
    """
    Execute Steps 0, 2-5 (or Step F for fact/record) of Citation_Verify_Rules.md.
    `quote` should come from `step1_extract_quote(...)`.
    """
    ctype = citation_type or step0_classify_citation_type(
        paragraph=paragraph or quote,
        quote=quote,
        is_indirect_lower=is_indirect_lower,
    )

    if ctype == "unknown" and not paragraph and not citation_type:
        # Backwards-compatible API for callers supplying a bare doctrine quote.
        ctype = "doctrine"

    if ctype == "unknown":
        return VerificationResult(citation_type=ctype, fidelity=None, attribution=None)

    if ctype == "procedural":
        return VerificationResult(
            citation_type="procedural",
            fact_support=None,
            fidelity=None,
            attribution=None,
            primary_stance="indirect_lower",
            main_label="原審見解",
            secondary_label=None,
        )

    # Judgment text alone cannot establish the contents of a separate record.
    if ctype == "record":
        text = record_text
    else:
        text = cited_fulltext or step2_fetch_cited_fulltext(
            case_id=case_id,
            fjud_id=fjud_id,
            fulltext_provider=fulltext_provider,
        )

    if ctype in ("fact", "record"):
        if ctype == "fact" and quote and paragraph.count(quote) == 1 and not _DOCKET.search(quote):
            bracket = re.match(r"\s*[（(][^（）()。]*[）)]", paragraph.partition(quote)[2])
            if bracket:
                quote += bracket.group()
        if not text:
            return VerificationResult(
                citation_type=ctype,
                fact_support="unverified",
                fidelity=None,
                attribution=None,
                primary_stance=FACT_SUPPORT_TO_STANCE["unverified"],
                main_label="事實援引" if ctype == "fact" else "卷證引用",
                secondary_label=FACT_SUPPORT_LABELS["unverified"],
            )
        fsup, missing_els, note, src_loc = stepF_verify_fact_support(
            quote, text, appeal_pending=appeal_pending, is_record=ctype == "record", case_id=case_id
        )
        if note and "確定與否未查證" in note and _has_local_upper_judgment(case_id, fjud_id, CASES_DIR):
            note = note.replace("確定與否未查證", "站內有上級審裁判，確定與否未查證")
        return VerificationResult(
            citation_type=ctype,
            fact_support=fsup,
            fidelity=None,
            attribution=None,
            primary_stance=FACT_SUPPORT_TO_STANCE[fsup],
            main_label="事實援引" if ctype == "fact" else "卷證引用",
            secondary_label=FACT_SUPPORT_LABELS[fsup],
            missing_clauses=missing_els,
            omitted_text=note,
            source_location=src_loc,
        )

    if not text:
        p_stance, m_lbl, s_lbl = step5_merge_stance("unverified", "unknown", is_indirect_lower)
        return VerificationResult(
            citation_type=ctype,
            fact_support=None,
            fidelity="unverified",
            attribution="unknown",
            primary_stance=p_stance,
            main_label=m_lbl,
            secondary_label=s_lbl,
        )

    fidelity, missing, omitted, matched_spans = step3_check_fidelity(quote, text, is_parallel=is_parallel)
    if fidelity == "not_found":
        p_stance, m_lbl, s_lbl = step5_merge_stance("not_found", "unknown", is_indirect_lower)
        return VerificationResult(
            citation_type=ctype,
            fact_support=None,
            fidelity="not_found",
            attribution="unknown",
            primary_stance=p_stance,
            main_label=m_lbl,
            secondary_label=s_lbl,
            missing_clauses=missing,
        )

    attribution, source_loc = step4_judge_attribution(text, matched_spans)
    p_stance, m_lbl, s_lbl = step5_merge_stance(fidelity, attribution, is_indirect_lower)
    return VerificationResult(
        citation_type=ctype,
        fact_support=None,
        fidelity=fidelity,
        attribution=attribution,
        primary_stance=p_stance,
        main_label=m_lbl,
        secondary_label=s_lbl,
        missing_clauses=missing,
        omitted_text=omitted,
        source_location=source_loc,
        matched_clauses=[c for _, _, c in matched_spans],
    )
