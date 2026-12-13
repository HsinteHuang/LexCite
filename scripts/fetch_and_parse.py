#!/usr/bin/env python3
"""
LexCite Official Judicial Yuan Open API Fetcher & Rule-Based Parser.
- Authenticates via https://data.judicial.gov.tw/jdg/api/Auth (00:00-06:00 CST)
- Fetches judgment JSON via /JDoc without printing any credentials or tokens
- Parses citations, stance (aligned / partial / indirect_lower), issues, arguments, and reasoning
- If JFULLPDF is present, downloads PDF to a temporary directory (never saved to repo)
  and generates PyMuPDF highlight screenshots into public/screenshots/<slug>/
"""
import json
import os
import pathlib
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

import pymupdf
from highlight_pdf import build_screenshot_filename, highlight_region

AUTH_URL = "https://data.judicial.gov.tw/jdg/api/Auth"
JDOC_URL = "https://data.judicial.gov.tw/jdg/api/JDoc"

COURT_PREFIX_MAP = {
    "TPS": "最高法院",
    "TPH": "臺灣高等法院",
    "TCH": "臺灣高等法院臺中分院",
    "TNH": "臺灣高等法院臺南分院",
    "KSH": "臺灣高等法院高雄分院",
    "HLH": "臺灣高等法院花蓮分院",
    "TPD": "臺灣臺北地方法院",
    "SLD": "臺灣士林地方法院",
    "PCD": "臺灣新北地方法院",
    "TYD": "臺灣桃園地方法院",
    "SCD": "臺灣新竹地方法院",
    "MLD": "臺灣苗栗地方法院",
    "TCD": "臺灣臺中地方法院",
    "NTD": "臺灣南投地方法院",
    "CHD": "臺灣彰化地方法院",
    "ULD": "臺灣雲林地方法院",
    "CYD": "臺灣嘉義地方法院",
    "TND": "臺灣臺南地方法院",
    "KSD": "臺灣橋頭地方法院",
    "CTD": "臺灣橋頭地方法院",
    "PTD": "臺灣屏東地方法院",
    "TTD": "臺灣臺東地方法院",
    "HLD": "臺灣花蓮地方法院",
    "ILD": "臺灣宜蘭地方法院",
    "KLD": "臺灣基隆地方法院",
    "PHD": "臺灣澎湖地方法院",
    "KMD": "福建金門地方法院",
    "LCD": "福建連江地方法院",
    "TPA": "臺北高等行政法院",
    "TCA": "臺中高等行政法院",
    "KSA": "高雄高等行政法院",
    "IPC": "智慧財產及商業法院",
}

CASE_TYPE_MAP = {
    "V": "民事",
    "M": "刑事",
    "A": "行政",
    "P": "懲戒",
    "C": "憲法",
}

EXCLUDE_WORDS = {"偵", "司執", "調", "聲", "訴願", "交", "他"}

CASE_PATTERN = re.compile(
    r"(?P<court>(?:最高|臺灣高等(?:法院(?:(?:臺中|臺南|高雄|花蓮)分院)?|(?:臺中|臺南|高雄|花蓮)分院)|臺灣[\u4e00-\u9fff]{2,4}地方法院|原審|本院|原法院))?"
    r"(?P<year>\d{2,3})\s*年度?\s*(?P<word>[\u4e00-\u9fff]{1,6})字第\s*(?P<nums>[\d、]+)\s*號"
    r"(?P<kind>(?:民事|刑事|行政)?(?:判決|裁定|判例))?"
)


def post_json(url: str, payload: dict, timeout: int = 30) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "LexCite-Bot/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"HTTP error {exc.code} calling {url}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error calling {url}: {exc.reason}") from None


def get_api_token() -> str:
    user = (os.environ.get("JUDICIAL_API_USER") or os.environ.get("OPENDATA_USER") or "").strip()
    password = (os.environ.get("JUDICIAL_API_PASSWORD") or os.environ.get("OPENDATA_PWD") or "").strip()
    if not user or not password:
        raise RuntimeError(
            "Missing JUDICIAL_API_USER / JUDICIAL_API_PASSWORD (or OPENDATA_USER / OPENDATA_PWD) environment variables."
        )
    res = post_json(AUTH_URL, {"user": user, "password": password})
    token = res.get("Token")
    if not token:
        err = res.get("error", "Authentication failed")
        raise RuntimeError(f"Judicial Yuan API auth error: {err}")
    return token


def normalize_jid_slug(jid: str) -> str:
    return jid.replace(",", "-")


def format_roc_date(yyyymmdd: str) -> tuple[str, str]:
    clean = re.sub(r"\D", "", yyyymmdd)
    if len(clean) != 8:
        return yyyymmdd, yyyymmdd
    y, m, d = int(clean[:4]), int(clean[4:6]), int(clean[6:8])
    roc_y = y - 1911
    return f"{y:04d}-{m:02d}-{d:02d}", f"民國 {roc_y} 年 {m:02d} 月 {d:02d} 日"


def build_fjud_urls(jid: str, has_pdf: bool) -> tuple[str, str | None]:
    parts = jid.split(",")
    court_code = parts[0]
    encoded_rest = "%2c".join(urllib.parse.quote(p, safe="") for p in parts[1:])
    encoded_full = f"{court_code}%2c{encoded_rest}" if encoded_rest else court_code
    web_url = f"https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id={encoded_full}"
    pdf_url = (
        f"https://judgment.judicial.gov.tw/FILES/{court_code}/{encoded_rest}.pdf"
        if has_pdf and encoded_rest
        else None
    )
    return web_url, pdf_url


NON_NAME_WORDS = {
    "公司", "銀行", "有限", "股份", "律師", "即", "等", "之", "係", "與", "對", "於",
    "向", "稱", "主張", "提起", "請求", "部分", "判決", "裁定", "法院", "檢察", "政府",
    "機構", "協會", "基金會", "合夥", "商行", "企業", "工程", "科技", "開發", "國際",
    "上訴", "被上", "原審", "本院", "證人", "訴外", "第三", "法定", "訴訟", "代理",
    "所有", "應有", "共有", "承受", "原名", "共同", "送達", "代收", "信託", "債權",
}


def mask_chinese_name(name: str) -> str:
    clean = re.sub(r"\s+", "", name)
    if len(clean) == 2:
        return f"{clean[0]}○"
    if len(clean) == 3:
        return f"{clean[0]}○{clean[2]}"
    if len(clean) == 4:
        return f"{clean[0]}○○{clean[3]}"
    return clean


def extract_party_names(full_text: str) -> list[str]:
    names: set[str] = set()
    header_end = re.search(r"(?:上列當事人間|主\s*文)", full_text)
    header = full_text[: header_end.start()] if header_end else full_text[:1200]

    role_line_re = re.compile(
        r"^(?:兼\s*)?(?:上\s*訴\s*人|被\s*上\s*訴\s*人|原\s*告|被\s*告|聲\s*請\s*人|相\s*對\s*人|"
        r"再\s*審\s*原\s*告|再\s*審\s*被\s*告|法\s*定\s*代\s*理\s*人|訴\s*訟\s*代\s*理\s*人|"
        r"複\s*代\s*理\s*人|辯\s*護\s*人|告\s*訴\s*人|自\s*訴\s*人|參\s*加\s*人|選\s*定\s*當\s*事\s*人|"
        r"視\s*同\s*上\s*訴\s*人|追\s*加\s*原\s*告|追\s*加\s*被\s*告)"
        r"[\s　:：]*(?:即[\s　]*)?([\u4e00-\u9fff](?:[\s　]?[\u4e00-\u9fff]){1,3})"
    )
    in_party_block = False
    for raw_ln in header.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m = role_line_re.match(ln)
        if m:
            in_party_block = True
            cand = re.sub(r"[\s　]+", "", m.group(1))
            cand = re.sub(r"(?:律師|即|等)$", "", cand)
            if 2 <= len(cand) <= 4 and not any(w in cand for w in NON_NAME_WORDS):
                names.add(cand)
        elif in_party_block and raw_ln[:1].isspace():
            m_cont = re.match(
                r"^(?:即[\s　]*)?([\u4e00-\u9fff](?:[\s　]?[\u4e00-\u9fff]){1,3})(?:\s|$|律師|（|\()",
                ln,
            )
            if m_cont:
                cand = re.sub(r"[\s　]+", "", m_cont.group(1))
                cand = re.sub(r"(?:律師|即|等)$", "", cand)
                if 2 <= len(cand) <= 4 and not any(w in cand for w in NON_NAME_WORDS):
                    names.add(cand)

        for m_alias in re.finditer(r"(?:原名|即)\s*([\u4e00-\u9fff]{2,4})(?=[）)之\s]|$)", ln):
            cand = m_alias.group(1)
            if 2 <= len(cand) <= 4 and not any(w in cand for w in NON_NAME_WORDS):
                names.add(cand)

    # Also catch explicit role + 2-4 char Chinese name in body
    for m in re.finditer(
        r"(?:上訴人|被上訴人|原告|被告|聲請人|相對人|訴外人|證人|共有人|第三人|被繼承人|即)\s*([\u4e00-\u9fff]{2,4})(?=[、，。於與係及為稱向對在之曾將（(]|$)",
        full_text,
    ):
        cand = m.group(1)
        if 2 <= len(cand) <= 4 and not any(w in cand for w in NON_NAME_WORDS):
            names.add(cand)

    return sorted(names, key=len, reverse=True)


def anonymize_text(text: str, party_names: list[str]) -> str:
    out = text
    for name in party_names:
        masked = mask_chinese_name(name)
        if masked != name:
            out = out.replace(name, masked)
    # Mask Taiwan National ID numbers if any
    out = re.sub(r"\b[A-Z][12]\d{8}\b", "[身分證號已遮隱]", out)
    return out


from verify_citations import step1_extract_quote, verify_citation


def infer_stance(
    paragraph: str,
    in_lower_block: bool,
    is_lower_preamble: bool,
    quote: str = "",
    case_id: str = "",
    fjud_id: str | None = None,
    fulltext_provider=None,
    is_parallel: bool = False,
):
    """
    Deprecated naive keyword fallback replaced by verify_citations.verify_citation().
    Never defaults to 'aligned' when cited fulltext is unavailable (Rule 5-2 -> 'unverified').
    """
    is_indirect_lower = bool(is_lower_preamble or in_lower_block)
    res = verify_citation(
        quote=quote or paragraph,
        case_id=case_id,
        fjud_id=fjud_id,
        fulltext_provider=fulltext_provider,
        is_indirect_lower=is_indirect_lower,
        is_parallel=is_parallel,
        paragraph=paragraph,
    )
    if res.fidelity == "unverified" and is_indirect_lower:
        res.primary_stance = "indirect_lower"
        res.main_label = "原審見解"
    return res


COURT_LOOKBACK_RE = re.compile(
    r"(最高法院|臺灣高等(?:法院(?:(?:臺中|臺南|高雄|花蓮)分院)?|(?:臺中|臺南|高雄|花蓮)分院)|臺灣[\u4e00-\u9fff]{2,4}地方法院|"
    r"智慧財產及商業法院|臺[北中南高]高等行政法院|原審|原法院|本院)"
)


def unwrap_jfull_paragraphs(full_text: str) -> list[str]:
    """Rejoin 28-char hard-wrapped lines in OpenData JFULL into logical paragraphs."""
    lines = [re.sub(r"^\s+", "", ln.rstrip()) for ln in full_text.replace("\r\n", "\n").splitlines()]
    paragraphs: list[str] = []
    buf = ""
    heading_re = re.compile(r"^(?:主\s*文|理\s*由|事\s*實|[一二三四五六七八九十]+、|\([一二三四五六七八九十]+\)|（[一二三四五六七八九十]+）)")
    for ln in lines:
        if not ln:
            if buf:
                paragraphs.append(buf)
                buf = ""
            continue
        if buf and heading_re.match(ln):
            paragraphs.append(buf)
            buf = ln
            continue
        buf = (buf + ln) if buf else ln
        if buf.endswith(("。", "！", "？")):
            paragraphs.append(buf)
            buf = ""
    if buf:
        paragraphs.append(buf)
    return paragraphs


def extract_citations(
    full_text: str,
    self_case_no: str,
    court_name: str,
    case_type: str,
    fulltext_provider=None,
) -> list[dict]:
    paragraphs = unwrap_jfull_paragraphs(full_text)
    normalized_text = "\n".join(paragraphs)

    # Identify lower-court block boundaries: 原審以 ... 為其心證之所由得 / 判斷之基礎
    lower_spans = []
    for m in re.finditer(
        r"(?:原審|原判決)(?:係)?以[\s\S]{10,1800}?(?:為其心證之所由得|為其判斷之基礎|為其主要論據)",
        normalized_text,
    ):
        lower_spans.append((m.start(), m.end()))

    cited_map: dict[str, dict] = {}
    offset = 0

    for p_idx, para in enumerate(paragraphs):
        pos = normalized_text.find(para, offset)
        offset = pos + len(para) if pos != -1 else offset
        in_lower_block = any(s <= pos <= e for s, e in lower_spans)
        is_preamble = p_idx < 10 and "提起上訴" in para

        for m in CASE_PATTERN.finditer(para):
            word = m.group("word")
            if word in EXCLUDE_WORDS or any(w in word for w in ["偵", "司執", "調"]):
                continue

            raw_court = (m.group("court") or "").strip()
            if not raw_court:
                prefix = para[max(0, m.start() - 35) : m.start()]
                lookbacks = COURT_LOOKBACK_RE.findall(prefix)
                if lookbacks:
                    raw_court = lookbacks[-1]

            if raw_court in {"本院", "原法院"}:
                resolved_court = court_name
            elif raw_court == "原審":
                resolved_court = "原審法院"
            elif raw_court:
                resolved_court = raw_court
            else:
                continue

            year = m.group("year")
            kind = m.group("kind") or f"{case_type}判決"
            nums = [n.strip() for n in m.group("nums").split("、") if n.strip()]
            quote = step1_extract_quote(para, m.start())
            lp = max(para.rfind("（", 0, m.start() + 1), para.rfind("(", 0, m.start() + 1))
            rp = min(
                para.find("）", m.end()) if para.find("）", m.end()) != -1 else len(para),
                para.find(")", m.end()) if para.find(")", m.end()) != -1 else len(para),
            )
            last_close = max(para.rfind("）", 0, m.start()), para.rfind(")", 0, m.start()))
            paren_seg = para[lp:rp+1] if lp > last_close and rp < len(para) else ""
            # Inline citations need the outcome following the docket number.
            if not paren_seg:
                suffix = re.split(r"。|[（(][^（）()]*參照[）)]", para[m.end():], 1)[0]
                quote = quote + m.group() + suffix
            local_context = quote + paren_seg
            is_parallel = len(nums) > 1 or len(list(CASE_PATTERN.finditer(paren_seg))) > 1

            for num in nums:
                case_no = f"{resolved_court} {year} 年度{word}字第 {num} 號"
                if self_case_no.replace(" ", "") in case_no.replace(" ", ""):
                    continue

                cid = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", f"{resolved_court}-{year}-{word}-{num}").strip("-")
                # Rule 1-3: verify each parallel citation independently
                vres = infer_stance(
                    local_context,
                    in_lower_block,
                    is_preamble,
                    quote=quote,
                    case_id=cid,
                    fulltext_provider=fulltext_provider,
                    is_parallel=is_parallel,
                )
                stance = vres.primary_stance

                stance_labels = {
                    "aligned": "見解相符（aligned）",
                    "partial": "部分支持（partial）",
                    "indirect_lower": "原審見解（indirect_lower）",
                    "lower_affirmed": "原審見解（最高法院維持）",
                    "not_found": "原文找不到（not_found）",
                    "unverified": "未核對（unverified）",
                }
                if cid not in cited_map:
                    cited_map[cid] = {
                        "id": cid,
                        "caseNumber": case_no,
                        "court": resolved_court,
                        "caseCategory": kind,
                        "primaryStance": stance,
                        "citationType": vres.citation_type,
                        "factSupport": vres.fact_support,
                        "fidelity": vres.fidelity,
                        "attribution": vres.attribution,
                        "missingClauses": vres.missing_clauses,
                        "omittedText": vres.omitted_text,
                        "sourceLocation": vres.source_location,
                        "summary": f"於本判決引述 {case_no}，核對結果為「{stance_labels.get(stance, stance)}」。",
                        "occurrences": [],
                        "fjudUrl": "https://judgment.judicial.gov.tw/FJUD/default.aspx",
                        "fjudPdfUrl": None,
                    }
                cited_map[cid]["occurrences"].append(
                    {
                        "section": "判決內文引述",
                        "stance": stance,
                        "excerpt": para[:420] + ("…" if len(para) > 420 else ""),
                    }
                )
                # Priority: partial > aligned > lower_affirmed > indirect_lower > not_found > unverified
                priority = {
                    "partial": 5,
                    "aligned": 4,
                    "lower_affirmed": 3,
                    "indirect_lower": 2,
                    "not_found": 1,
                    "unverified": 0,
                }
                cur = cited_map[cid]["primaryStance"]
                if priority.get(stance, 0) > priority.get(cur, 0):
                    cited_map[cid]["primaryStance"] = stance
                    cited_map[cid]["fidelity"] = vres.fidelity
                    cited_map[cid]["attribution"] = vres.attribution
                    cited_map[cid]["missingClauses"] = vres.missing_clauses
                    cited_map[cid]["omittedText"] = vres.omitted_text
                    cited_map[cid]["sourceLocation"] = vres.source_location
                    cited_map[cid]["summary"] = (
                        f"於本判決引述 {case_no}，核對結果為「{stance_labels.get(stance, stance)}」。"
                    )

    return list(cited_map.values())


def extract_reasoning_sections(full_text: str) -> list[dict]:
    """Extract sections from 得心證之理由, 本院之判斷, or 理 由."""
    paragraphs = unwrap_jfull_paragraphs(full_text)
    joined = "\n".join(paragraphs)
    m = re.search(
        r"(?:得心證之理由|本院之判斷|認定犯罪事實所憑之證據及理由|理\s*由)[：:\s]*([\s\S]+?)(?:\n\s*[一二三四五六七八九十]+、據上論結|\n\s*中\s*華\s*民\s*國)",
        joined,
    )
    body = m.group(1) if m else joined
    chunks = [c.strip() for c in re.split(r"\n(?=\s*[一二三四五六七八九十㈠-㈩]、?)", body) if len(c.strip()) > 30]
    results = []
    for idx, ch in enumerate(chunks[:5], 1):
        first_line = ch.splitlines()[0].strip()[:40]
        summary = re.sub(r"\s+", "", ch)[:240]
        results.append(
            {
                "section": f"得心證之理由（{idx}）｜{first_line}",
                "summary": summary + ("…" if len(ch) > 240 else ""),
            }
        )
    return results


def download_temp_pdf(pdf_api_url: str, token: str, dest_path: pathlib.Path) -> bool:
    try:
        req = urllib.request.Request(
            pdf_api_url,
            headers={"User-Agent": "LexCite-Bot/1.0"},
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            dest_path.write_bytes(resp.read())
        return dest_path.exists() and dest_path.stat().st_size > 1000
    except Exception:
        return False


def try_generate_screenshots(
    pdf_path: pathlib.Path,
    slug: str,
    citations: list[dict],
    redact_names: list[str] | None = None,
) -> None:
    out_dir = pathlib.Path("public/screenshots") / slug
    with pymupdf.open(str(pdf_path)) as doc:
        for c in citations:
            for o_idx, occ in enumerate(c["occurrences"], 1):
                excerpt_clean = re.sub(r"\s+", "", occ["excerpt"])
                anchor = excerpt_clean[:18]
                if len(anchor) < 8:
                    continue
                for p_idx, page in enumerate(doc, 1):
                    page_text = re.sub(r"\s+", "", page.get_text())
                    if anchor in page_text:
                        fname = build_screenshot_filename(c["id"], f"{p_idx:02d}", o_idx)
                        try:
                            highlight_region(
                                doc,
                                page_num_1based=p_idx,
                                block_start_anchor=anchor,
                                block_end_anchor=anchor,
                                block_stance=occ["stance"],
                                highlights=[(anchor, occ["stance"])],
                                out_path=out_dir / fname,
                                redact_names=redact_names,
                            )
                            occ["highlightPage"] = p_idx
                            occ["highlightImage"] = f"/screenshots/{slug}/{fname}"
                        except Exception:
                            pass
                        break


def process_judgment_dict(doc_json: dict, fallback_jid: str = "", api_token: str = "") -> pathlib.Path:
    actual_jid = doc_json.get("JID", fallback_jid)
    if not actual_jid:
        raise RuntimeError("Missing JID in judgment JSON.")
    parts = actual_jid.split(",")
    court_code = parts[0]
    court_name = COURT_PREFIX_MAP.get(court_code[:3], court_code[:3])
    case_type = CASE_TYPE_MAP.get(court_code[3:4], "民事")
    jyear = doc_json.get("JYEAR", parts[1] if len(parts) > 1 else "")
    jcase = doc_json.get("JCASE", parts[2] if len(parts) > 2 else "")
    jno = doc_json.get("JNO", parts[3] if len(parts) > 3 else "")
    jdate = doc_json.get("JDATE", parts[4] if len(parts) > 4 else "")
    jtitle = doc_json.get("JTITLE", "裁判")

    if "JFULLX" in doc_json:
        jfullx = doc_json.get("JFULLX") or {}
        full_text = jfullx.get("JFULLCONTENT", "")
        jfull_pdf = (jfullx.get("JFULLPDF") or "").strip()
        has_pdf = jfullx.get("JFULLTYPE") == "file" or bool(jfull_pdf)
        source_label = "司法院開放 API"
    else:
        full_text = doc_json.get("JFULL", "")
        jfull_pdf = ""
        has_pdf = bool((doc_json.get("JPDF") or "").strip())
        source_label = "司法院 OpenData（初版關聯圖）"

    iso_date, roc_date = format_roc_date(jdate)
    fjud_url, fjud_pdf_url = build_fjud_urls(actual_jid, has_pdf)
    case_number = f"{jyear} 年度{jcase}字第 {jno} 號"
    slug = normalize_jid_slug(actual_jid)

    citations = extract_citations(full_text, case_number, court_name, case_type)
    reasoning = extract_reasoning_sections(full_text)
    party_names = extract_party_names(full_text)

    if jfull_pdf and api_token:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_pdf = pathlib.Path(tmpdir) / "judgment.pdf"
            if download_temp_pdf(jfull_pdf, api_token, tmp_pdf):
                try_generate_screenshots(tmp_pdf, slug, citations, redact_names=party_names)
    if party_names:
        for r in reasoning:
            r["section"] = anonymize_text(r["section"], party_names)
            r["summary"] = anonymize_text(r["summary"], party_names)
        for c in citations:
            c["summary"] = anonymize_text(c["summary"], party_names)
            for occ in c["occurrences"]:
                occ["excerpt"] = anonymize_text(occ["excerpt"], party_names)

    aligned_cnt = sum(1 for c in citations if c["primaryStance"] == "aligned")
    partial_cnt = sum(1 for c in citations if c["primaryStance"] == "partial")
    lower_cnt = sum(1 for c in citations if c["primaryStance"] == "indirect_lower")
    lower_affirmed_cnt = sum(1 for c in citations if c["primaryStance"] == "lower_affirmed")
    not_found_cnt = sum(1 for c in citations if c["primaryStance"] == "not_found")
    unverified_cnt = sum(1 for c in citations if c["primaryStance"] == "unverified")

    fidelity_counts: dict[str, int] = {}
    attribution_counts: dict[str, int] = {}
    for c in citations:
        fid = c.get("fidelity") or "unverified"
        attr = c.get("attribution") or "unknown"
        fidelity_counts[fid] = fidelity_counts.get(fid, 0) + 1
        attribution_counts[attr] = attribution_counts.get(attr, 0) + 1

    case_obj = {
        "slug": slug,
        "fjudId": actual_jid,
        "title": f"{court_name} {case_number}{case_type}判決",
        "court": court_name,
        "caseNumber": case_number,
        "caseType": case_type,
        "cause": jtitle,
        "judgmentDate": iso_date,
        "rocDate": roc_date,
        "fjudUrl": fjud_url,
        "fjudPdfUrl": fjud_pdf_url,
        "overview": f"本案係 {court_name} {case_number}（案由：{jtitle}），裁判日期 {roc_date}，經{source_label}擷取並自動解析引用脈絡。",
        "reasoning": reasoning,
        "stats": {
            "totalCitations": len(citations),
            "alignedCount": aligned_cnt,
            "partialCount": partial_cnt,
            "indirectLowerCount": lower_cnt,
            "lowerAffirmedCount": lower_affirmed_cnt,
            "notFoundCount": not_found_cnt,
            "unverifiedCount": unverified_cnt,
            "fidelityCounts": fidelity_counts,
            "attributionCounts": attribution_counts,
        },
        "citations": citations,
    }

    out_path = pathlib.Path("src/data/cases") / f"{slug}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(case_obj, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"Generated {out_path} (citations={len(citations)}, has_pdf={has_pdf})")
    return out_path


def process_jid(jid: str) -> pathlib.Path:
    token = get_api_token()
    doc_json = post_json(JDOC_URL, {"token": token, "j": jid})
    if "error" in doc_json:
        raise RuntimeError(f"API error for {jid}: {doc_json['error']}")
    return process_judgment_dict(doc_json, fallback_jid=jid, api_token=token)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--from-json":
        raw_doc = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding="utf-8"))
        process_judgment_dict(raw_doc)
    elif len(sys.argv) >= 2:
        process_jid(sys.argv[1].strip())
    else:
        print("Usage: python3 scripts/fetch_and_parse.py <JID> | --from-json <path>", file=sys.stderr)
        sys.exit(1)
