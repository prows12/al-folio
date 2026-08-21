#!/usr/bin/env python3
"""Download CSAT Korean 해설 PDFs and attach them to each passage folder.

Sources (홀수형, 국어/언어 only):
  - EBSi 기출문제 목록 (시행 2006–2025 → 2007–2026학년도)
  - savetest.com 수능 게시글 (1994–2006학년도 및 EBSi 공백 보완)
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from collections import defaultdict
from html import unescape
from pathlib import Path

import pymupdf
import requests

ROOT = Path("/workspace/수능_언어영역")
OUT = ROOT / "지문"
RAW = Path("/tmp/suneung-해설")
TEXT_CACHE = Path("/tmp/suneung-해설-text")
MANIFEST = ROOT / "해설_목록.json"

SESSION = requests.Session()
SESSION.headers.update(
    {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
    }
)

EBS_LIST = "https://www.ebsi.co.kr/ebs/xip/xipc/previousPaperListAjax.ajax"
EBS_FILE = "https://wdown.ebsi.co.kr/W61001/01exam"
EBS_PAGE = "https://www.ebsi.co.kr/ebs/xip/xipc/previousPaperList.ebs"

# savetest post IDs known to be 수능 (calendar-year of exam in the title)
SAVETEST_SEEDS = [
    1250, 1249, 1248, 1247, 1246, 1245, 1244, 1243, 1242, 1241, 1240,
    1235, 1229, 43, 247, 1089, 1104, 1069, 1267, 1326, 1353, 1362,
    1369, 1448, 1455, 1489,
]

CIRCLED = {"①": "1", "②": "2", "③": "3", "④": "4", "⑤": "5"}
CIRCLED_REV = {v: k for k, v in CIRCLED.items()}

Q_START_RE = re.compile(
    r"(?m)^[ \t]*(\d{1,2})\s*[\.．]\s+(?![①②③④⑤])(\S[^\n]{0,120})"
)
ANSWER_KEY_RE = re.compile(r"(\d{1,2})\s*[\.．]\s*([①②③④⑤])")
ANSWER_IN_EXP = re.compile(
    r"(?:정답|정 답|\[답\]|［답］)\s*[:：]?\s*([①②③④⑤1-5])"
)
GROUP_HEAD_RE = re.compile(r"\[(\d+)\s*[~\-–—－～∼]\s*(\d+)\]")


def get(url: str, **kw) -> requests.Response:
    kw.setdefault("timeout", 60)
    headers = kw.pop("headers", {})
    if "daumcdn.net" in url or "kakaocdn.net" in url:
        headers.setdefault("Referer", "https://savetest.com/")
    elif "ebsi.co.kr" in url:
        headers.setdefault("Referer", "https://www.ebsi.co.kr/")
    kw["headers"] = headers
    for i in range(5):
        try:
            r = SESSION.get(url, **kw)
            if r.status_code in (429, 500, 502, 503, 504, 403):
                time.sleep(1.5 * (i + 1))
                continue
            return r
        except requests.RequestException:
            time.sleep(2**i)
    raise RuntimeError(f"GET failed: {url}")


def post(url: str, data, **kw) -> requests.Response:
    kw.setdefault("timeout", 60)
    for i in range(5):
        try:
            r = SESSION.post(url, data=data, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(2**i)
                continue
            return r
        except requests.RequestException:
            time.sleep(2**i)
    raise RuntimeError(f"POST failed: {url}")


def existing_exam_folders() -> dict[str, Path]:
    return {p.name: p for p in sorted(OUT.iterdir()) if p.is_dir()}


def classify_title(title: str) -> dict:
    """Map an EBSi/savetest title to archive folder + elective + odd/even."""
    t = re.sub(r"\s+", " ", unescape(title)).strip()
    even = "짝수" in t
    odd = "홀수" in t or not even
    elective = "공통"
    if "화법과" in t and "작문" in t:
        elective = "화법과작문"
    elif "언어와" in t and "매체" in t:
        elective = "언어와매체"
    ab = ""
    if re.search(r"\bA형\b|Ａ형", t) or "국어A" in t or "국어 A" in t:
        ab = "A형"
    elif re.search(r"\bB형\b|Ｂ형", t) or "국어B" in t or "국어 B" in t:
        ab = "B형"
    round_tag = ""
    if "1차" in t:
        round_tag = "1차"
    elif "2차" in t:
        round_tag = "2차"
    m = re.search(r"(19|20)\d{2}\s*학년도", t)
    year = int(m.group(0)[:4]) if m else None
    if year is None:
        m2 = re.search(r"(19|20)\d{2}", t)
        if m2:
            cal = int(m2.group(0))
            # savetest titles use calendar year of exam; 수능은 다음 학년도
            # 1993 1/2차 → 1994학년도
            year = cal + 1
    folder = None
    if year:
        if round_tag:
            folder = f"{year}학년도_{round_tag}"
        elif ab:
            folder = f"{year}학년도_{ab}"
        else:
            folder = f"{year}학년도"
    return {
        "title": t,
        "year": year,
        "folder": folder,
        "elective": elective,
        "odd": odd and not even,
        "ab": ab,
        "round": round_tag,
    }


def collect_ebsi() -> list[dict]:
    print("== EBSi 목록 ==")
    SESSION.get(EBS_PAGE, params={"targetCd": "D300"}, timeout=60)
    items = []
    for year in range(2005, 2027):
        data = {
            "targetCd": "D300",
            "yearList": str(year),
            "monthList": "11,12",
            "arOrd": "1",
            "subjIdList": "140117,140118,korPast",
            "sort": "recent",
            "year": str(year),
            "month": ["11", "12"],
            "sFormPartKor": ["140117", "140118", "korPast"],
            "currentPage": "1",
        }
        r = post(
            EBS_LIST,
            data,
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Referer": EBS_PAGE,
            },
        )
        html = r.text
        boxes = re.split(r'<div class="qus_box kor">', html)[1:]
        year_items = 0
        for box in boxes:
            tm = re.search(r'class="qus_tit">([^<]+)', box)
            if not tm:
                continue
            title = unescape(re.sub(r"&nbsp;", " ", tm.group(1)))
            if "대학수학능력시험" not in title:
                continue
            hsj = re.search(r"goDownLoadH\('(/[^']+\.pdf)'", box)
            if not hsj:
                continue
            meta = classify_title(title)
            if not meta["odd"]:
                continue
            rec = {
                **meta,
                "source": "EBSi",
                "url": EBS_FILE + hsj.group(1),
                "rel": hsj.group(1),
            }
            items.append(rec)
            year_items += 1
            print(f"  {year} {title} -> {rec['folder']} {rec['elective']}")
        if year_items == 0:
            print(f"  {year}: 수능 해설 없음")
        time.sleep(0.15)
    return items


def savetest_filename_ok(name: str) -> bool:
    n = unescape(name)
    n = n.replace("&amp;", "&")
    if not n.lower().endswith((".pdf", ".hwp")):
        return False
    if "중국어" in n:
        return False
    korish = ("국어" in n) or ("언어" in n)
    expl = ("해설" in n) or ("정답&" in n) or ("정답," in n) or ("정답，" in n)
    # avoid 정답표-only tiny files when a 해설 exists; still allow 정답&해설
    if "정답.pdf" in n and "해설" not in n:
        return False
    if not korish:
        return False
    if not expl:
        return False
    if "모의" in n or "학평" in n or "학력평가" in n:
        return False
    return True


def parse_savetest_post(pid: int) -> dict | None:
    url = f"https://savetest.com/{pid}"
    r = get(url)
    if r.status_code != 200:
        return None
    html = r.text
    tm = re.search(r"<title>([^<]+)</title>", html)
    title = unescape(tm.group(1)) if tm else ""
    if "대학수학능력시험" not in title and "대수능" not in title:
        return None
    if "모의고사" in title or "학력평가" in title or "모의평가" in title:
        return None
    files = []
    for m in re.finditer(
        r'<a href="(https://blog\.kakaocdn\.net/[^"]+)"[^>]*>[\s\S]{0,400}?'
        r'class="name">([^<]+)</span>',
        html,
    ):
        files.append((unescape(m.group(2)), unescape(m.group(1)).replace("&amp;", "&")))
    for m in re.finditer(
        r'<a href="(https://t1\.daumcdn\.net/cfile/tistory/[^"]+)"[^>]*>([\s\S]{0,800}?)</a>',
        html,
    ):
        inner = re.sub(r"<[^>]+>", " ", m.group(2))
        inner = re.sub(r"\s+", " ", unescape(inner)).strip()
        if inner:
            files.append((inner, unescape(m.group(1))))
    related = set()
    for m in re.finditer(
        r'href="(?:https://savetest\.com)?/(\d+)"[^>]*>([^<]{0,180})', html
    ):
        rt = unescape(m.group(2))
        if "모의고사" in rt or "학력평가" in rt or "모의평가" in rt:
            continue
        if "대학수학능력시험" in rt or re.search(r"(19|20)\d{2}년.{0,8}수능", rt):
            related.add(int(m.group(1)))
    kor_files = [(n, u) for n, u in files if savetest_filename_ok(n)]
    return {
        "id": pid,
        "title": title,
        "url": url,
        "files": kor_files,
        "all_names": [n for n, _ in files],
        "related": sorted(related),
        **classify_title(title),
        "source": "savetest",
    }


def collect_savetest() -> list[dict]:
    print("== savetest 목록 ==")
    seen: set[int] = set()
    queue = list(SAVETEST_SEEDS)
    posts = []
    while queue:
        pid = queue.pop(0)
        if pid in seen:
            continue
        seen.add(pid)
        try:
            post_info = parse_savetest_post(pid)
        except Exception as e:
            print(f"  savetest {pid} error: {e}")
            continue
        time.sleep(0.2)
        if not post_info:
            continue
        print(
            f"  #{pid} {post_info['title'][:70]} files={len(post_info['files'])} "
            f"folder={post_info.get('folder')}"
        )
        if post_info["files"]:
            posts.append(post_info)
        for rid in post_info.get("related") or []:
            if rid not in seen:
                queue.append(rid)
    items = []
    for p in posts:
        files = p["files"]
        # prefer PDF 해설 over HWP when both exist
        pdfs = [(n, u) for n, u in files if n.lower().endswith(".pdf")]
        hwps = [(n, u) for n, u in files if n.lower().endswith(".hwp")]
        chosen = pdfs if pdfs else hwps
        for name, href in chosen:
            meta = classify_title(p["title"] + " " + name)
            # filename may carry A/B or elective more clearly
            if "화법" in name:
                meta["elective"] = "화법과작문"
            if "언어와" in name or "매체" in name:
                meta["elective"] = "언어와매체"
            if "A형" in name:
                meta["ab"] = "A형"
                if meta["year"]:
                    meta["folder"] = f"{meta['year']}학년도_A형"
            if "B형" in name:
                meta["ab"] = "B형"
                if meta["year"]:
                    meta["folder"] = f"{meta['year']}학년도_B형"
            items.append(
                {
                    **meta,
                    "source": "savetest",
                    "url": href,
                    "filename": name,
                    "post": p["id"],
                    "title": f"{p['title']} / {name}",
                }
            )
    return items


def safe_name(s: str) -> str:
    s = re.sub(r"[^\w가-힣._-]+", "_", s)
    return s[:120]


def download_pdf(item: dict) -> Path | None:
    RAW.mkdir(parents=True, exist_ok=True)
    folder = item.get("folder") or "unknown"
    elec = item.get("elective") or "공통"
    src = item.get("source")
    extra = Path(urllib.parse.urlparse(item["url"]).path).stem[-12:]
    ext = ".hwp" if str(item.get("filename") or item.get("url")).lower().endswith(".hwp") else ".pdf"
    stem = safe_name(f"{folder}_{elec}_{src}_{extra}")
    dest = RAW / f"{stem}{ext}"
    if dest.exists() and dest.stat().st_size > 1000:
        item["local"] = str(dest)
        return dest
    print(f"  DL {item.get('title','')[:80]}")
    r = get(item["url"])
    if r.status_code != 200 or len(r.content) < 500:
        print(f"    fail {r.status_code} {len(r.content)}")
        return None
    if r.content[:4] == b"%PDF":
        dest = dest.with_suffix(".pdf")
    elif r.content[:4] == b"\xd0\xcf\x11\xe0":
        dest = dest.with_suffix(".hwp")
    else:
        print(f"    unknown type {r.headers.get('content-type')} magic={r.content[:8]!r}")
        return None
    if dest.exists() and dest.stat().st_size > 1000:
        item["local"] = str(dest)
        return dest
    dest.write_bytes(r.content)
    item["local"] = str(dest)
    return dest


def hwp_text(path: Path) -> str:
    import olefile
    import zlib

    ole = olefile.OleFileIO(path)
    chunks = []
    i = 0
    while True:
        name = ["BodyText", f"Section{i}"]
        if not ole.exists(name):
            break
        raw = ole.openstream(name).read()
        try:
            data = zlib.decompress(raw, -15)
        except Exception:
            data = raw
        buf = data.decode("utf-16le", "replace")
        parts = re.findall(
            r"(?:[가-힣A-Za-z0-9①②③④⑤\[\]\(\)\.\,\'\"~\-–—…·:：;%<>\s]{6,})",
            buf,
        )
        chunks.extend(p.strip() for p in parts if re.search(r"[가-힣]", p))
        i += 1
    text = "\n".join(chunks)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def pdf_text(pdf: Path, force: bool = False) -> tuple[str, str]:
    TEXT_CACHE.mkdir(parents=True, exist_ok=True)
    cache = TEXT_CACHE / (pdf.stem + ".txt")
    if not force and cache.exists() and cache.stat().st_size > 200:
        return cache.read_text(encoding="utf-8"), "cache"
    if pdf.suffix.lower() == ".hwp":
        text = hwp_text(pdf)
        cache.write_text(text, encoding="utf-8")
        return text, "hwp"
    doc = pymupdf.open(pdf)
    parts = []
    native_chars = 0
    for page in doc:
        t = page.get_text("text") or ""
        parts.append(t)
        native_chars += len(re.sub(r"\s+", "", t))
    text = "\n".join(parts)
    method = "native"
    if native_chars < 400:
        try:
            import subprocess
            import tempfile

            ocr_parts = []
            for i, page in enumerate(doc):
                pix = page.get_pixmap(dpi=180)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                    pix.save(tmp.name)
                    path = tmp.name
                try:
                    r = subprocess.run(
                        ["tesseract", path, "stdout", "-l", "kor", "--psm", "6", "--oem", "1"],
                        capture_output=True,
                        timeout=90,
                    )
                    ocr_parts.append(r.stdout.decode("utf-8", "replace"))
                finally:
                    Path(path).unlink(missing_ok=True)
            text = "\n".join(ocr_parts)
            method = "ocr"
        except Exception as e:
            print(f"    OCR skip {pdf.name}: {e}")
    cache.write_text(text, encoding="utf-8")
    return text, method


def parse_answer_table(text: str) -> dict[int, str]:
    head = text[:3500]
    out = {}
    for n, a in ANSWER_KEY_RE.findall(head):
        i = int(n)
        if 1 <= i <= 60:
            out[i] = a
    return out


def split_explanations(text: str) -> dict[int, str]:
    """Split 해설 text into {question_number: body}."""
    text = text.replace("\xa0", " ")
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if s in {"홀수형", "짝수형", "국어 영역", "언어 영역", "해 설", "해설"}:
            continue
        lines.append(line.rstrip())
    blob = "\n".join(lines)
    matches = []
    for m in Q_START_RE.finditer(blob):
        n = int(m.group(1))
        rest = m.group(2)
        if not (1 <= n <= 60):
            continue
        # skip answer-key rows like "01. ③"
        if rest[:1] in CIRCLED:
            continue
        if re.match(r"^[①②③④⑤]", rest):
            continue
        matches.append((m.start(), n))
    cleaned = []
    last = 0
    for pos, n in matches:
        if cleaned and n == cleaned[-1][1]:
            continue
        if cleaned and n < last and n <= 45 and last >= 30:
            last = 0
        if n >= last or (n < last and n >= 35 and last >= 34):
            cleaned.append((pos, n))
            last = n
    if not cleaned:
        return {}
    out: dict[int, str] = {}
    for i, (pos, n) in enumerate(cleaned):
        end = cleaned[i + 1][0] if i + 1 < len(cleaned) else len(blob)
        body = blob[pos:end].strip()
        body = re.sub(r"\n{3,}", "\n\n", body)
        if n in out and len(body) <= len(out[n]):
            continue
        out[n] = body
    return out


def split_group_intros(text: str) -> dict[tuple[int, int], str]:
    blob = text.replace("\xa0", " ")
    heads = list(GROUP_HEAD_RE.finditer(blob))
    qpos = [m.start() for m in Q_START_RE.finditer(blob)]
    out = {}
    for i, m in enumerate(heads):
        start, end = int(m.group(1)), int(m.group(2))
        after = m.end()
        nxt = heads[i + 1].start() if i + 1 < len(heads) else len(blob)
        q_after = min((p for p in qpos if p > after), default=nxt)
        intro = blob[after:min(nxt, q_after)].strip()
        intro = re.sub(r"\n{3,}", "\n\n", intro)
        if len(intro) >= 40:
            out[(start, end)] = intro[:2500]
    return out


def clean_body(n: int, body: str) -> str:
    lines = []
    for line in body.splitlines():
        s = line.strip()
        if re.fullmatch(r"\d{1,2}\s*[\.．]\s*[①②③④⑤]", s):
            continue
        if s.startswith("■ ["):
            continue
        if s.startswith("최근 수정일") or s.startswith("*최근 수정일"):
            continue
        if re.fullmatch(r"\d{1,2}", s) and int(s) <= 40:
            continue
        lines.append(line.rstrip())
    body = "\n".join(lines)
    for m in GROUP_HEAD_RE.finditer(body):
        s, e = int(m.group(1)), int(m.group(2))
        if not (s <= n <= e) and m.start() > 30:
            body = body[: m.start()]
            break
    return re.sub(r"\n{3,}", "\n\n", body).strip()


def extract_answer(body: str, table: dict[int, str] | None = None, n: int | None = None) -> str | None:
    m = ANSWER_IN_EXP.search(body[:800])
    if not m:
        m = re.search(r"정답해설[^\n]{0,40}?([①②③④⑤])", body[:600])
    if m:
        tok = m.group(1)
        if tok in CIRCLED:
            return tok
        return CIRCLED_REV.get(tok, tok)
    if table and n in table:
        return table[n]
    return None


def load_groups(folder: Path) -> list[dict]:
    groups = []
    for d in sorted(folder.iterdir()):
        if not d.is_dir() or not (d / "meta.json").exists():
            continue
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        qpath = d / "문제.md"
        groups.append({"dir": d, "meta": meta, "문제": qpath})
    return groups


def render_exp_md(
    folder_name: str,
    meta: dict,
    items: list[tuple[int, str, str | None, str]],
    intro: str | None = None,
) -> str:
    lines = [
        f"# 해설 (문항 {meta['start']}–{meta['end']})",
        "",
        f"- 시험: {folder_name}",
        f"- 영역: {meta.get('domain','')}",
        f"- 구분: {meta.get('section','공통')}",
        "",
    ]
    if intro:
        lines += ["## 지문 해설", "", intro.strip(), ""]
    for n, body, ans, src in items:
        lines.append(f"## {n}번")
        if ans:
            lines.append(f"**정답:** {ans}")
        lines.append("")
        lines.append(f"출처: {src}")
        lines.append("")
        lines.append(body.strip())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def inject_into_questions(qmd: str, explanations: dict[int, tuple[str, str | None, str]]) -> str:
    """Insert a 해설 subsection under each ## N번 heading."""
    # strip previously injected 해설 blocks
    qmd = re.sub(r"\n### 해설\n[\s\S]*?(?=\n## |\Z)", "\n", qmd)
    parts = re.split(r"(?m)^(## \d+번)\s*$", qmd)
    if len(parts) == 1:
        return qmd
    out = [parts[0]]
    for i in range(1, len(parts), 2):
        head = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ""
        nm = re.search(r"\d+", head)
        n = int(nm.group()) if nm else None
        out.append(head + "\n")
        # keep existing body but if we have 해설, append before next
        if n in explanations:
            exp, ans, src = explanations[n]
            # ensure 정답 line
            if ans and "**정답:**" not in body:
                body = body.rstrip() + f"\n\n**정답:** {ans}\n"
            elif ans:
                body = re.sub(r"\*\*정답:\*\*\s*.*", f"**정답:** {ans}", body, count=1)
            body = body.rstrip() + "\n\n### 해설\n\n" + f"출처: {src}\n\n" + exp.strip() + "\n"
        out.append(body)
    return "".join(out)


def pick_explanation(bank: dict, n: int, section: str) -> tuple[str, str, str | None] | None:
    """bank keyed by (folder, elective) -> {n: (body, source, answer)}."""
    # try exact elective, then 공통, then any
    order = []
    if section in ("화법과작문", "언어와매체"):
        order.append(section)
    order.extend(["공통", "화법과작문", "언어와매체"])
    seen = set()
    for key in order:
        if key in seen:
            continue
        seen.add(key)
        recs = bank.get(key) or {}
        if n in recs:
            return recs[n]
    return None


def attach_all(downloaded: list[dict]) -> dict:
    # build bank: folder -> elective -> {n: (body, source, answer)}
    banks: dict[str, dict[str, dict[int, tuple[str, str, str | None]]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    intros: dict[str, dict[str, dict[tuple[int, int], str]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    tables: dict[str, dict[int, str]] = defaultdict(dict)
    extract_stats = []
    for item in downloaded:
        pdf = Path(item["local"]) if item.get("local") else None
        if not pdf or not pdf.exists():
            continue
        text, method = pdf_text(pdf, force=True)
        split = split_explanations(text)
        table = parse_answer_table(text)
        gintro = split_group_intros(text)
        folder = item.get("folder")
        elec = item.get("elective") or "공통"
        src = f"{item.get('source')} · {item.get('title','')}"
        extract_stats.append(
            {
                "folder": folder,
                "elective": elec,
                "source": item.get("source"),
                "method": method,
                "questions": sorted(split),
                "n": len(split),
                "answers_table": len(table),
                "chars": len(text),
                "file": pdf.name,
            }
        )
        print(f"  parse {pdf.name}: {len(split)}문항 / 정답표 {len(table)} ({method}, {len(text)}자)")
        if not folder:
            continue
        for n, a in table.items():
            tables[folder].setdefault(n, a)
        for key, intro in gintro.items():
            intros[folder][elec].setdefault(key, intro)
        for n, body in split.items():
            ans = extract_answer(body, table, n)
            prev = banks[folder][elec].get(n)
            if prev and len(prev[0]) >= len(body):
                continue
            banks[folder][elec][n] = (clean_body(n, body), src, ans)

    folders = existing_exam_folders()
    summary = []
    for fname, fpath in folders.items():
        bank = banks.get(fname) or {}
        groups = load_groups(fpath)
        attached_q = 0
        missing_q = 0
        for g in groups:
            meta = g["meta"]
            section = meta.get("section") or "공통"
            start, end = int(meta["start"]), int(meta["end"])
            items = []
            inj = {}
            for n in range(start, end + 1):
                got = pick_explanation(bank, n, section)
                if not got:
                    missing_q += 1
                    continue
                body, src, ans = got
                ans = ans or tables.get(fname, {}).get(n)
                if ans:
                    meta.setdefault("answers", {})
                    meta["answers"][str(n)] = ans
                meta.setdefault("explanation_source", src)
                items.append((n, body, ans, src))
                inj[n] = (body, ans, src)
                attached_q += 1
            intro = None
            for elec in (section, "공통", "화법과작문", "언어와매체"):
                cand = (intros.get(fname) or {}).get(elec) or {}
                if (start, end) in cand:
                    intro = cand[(start, end)]
                    break
            if items:
                (g["dir"] / "해설.md").write_text(
                    render_exp_md(fname, meta, items, intro), encoding="utf-8"
                )
                if g["문제"].exists():
                    qmd = g["문제"].read_text(encoding="utf-8")
                    g["문제"].write_text(inject_into_questions(qmd, inj), encoding="utf-8")
            meta["explanation_count"] = len(items)
            g["dir"].joinpath("meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        info = fpath / "00_시험정보.md"
        if info.exists():
            txt = info.read_text(encoding="utf-8")
            txt = re.sub(r"\n+- 해설 연결:.*", "", txt)
            txt = re.sub(r"\n각 지문 폴더의 `해설\.md`.*", "", txt)
            txt = txt.rstrip() + (
                f"\n\n- 해설 연결: {attached_q}문항 "
                f"(미연결 {missing_q}문항)\n"
                "각 지문 폴더의 `해설.md`와 `문제.md`의 해설 절을 보세요.\n"
            )
            info.write_text(txt, encoding="utf-8")
        summary.append(
            {
                "folder": fname,
                "attached": attached_q,
                "missing": missing_q,
                "electives": {k: len(v) for k, v in bank.items()},
            }
        )
        print(f"== {fname}: 연결 {attached_q}, 없음 {missing_q}")
    return {"extract": extract_stats, "attach": summary}


def resolve_folder(item: dict, folders: dict[str, Path]) -> str | None:
    folder = item.get("folder")
    blob = " ".join(
        str(item.get(k) or "") for k in ("title", "filename", "url", "rel")
    )
    year = item.get("year")
    if folder in folders:
        # 2014–2016: title may say 학년도 only while URL is korA/korB
        if folder.endswith("학년도") and f"{folder}_A형" in folders:
            if re.search(r"korA|_A형|A형", blob) and "화법" not in blob:
                return f"{folder}_A형"
            if re.search(r"korB|_B형|B형", blob) and "매체" not in blob:
                return f"{folder}_B형"
        return folder
    if not year:
        return None
    if year == 1994:
        if item.get("round") == "2차" or "2차" in blob:
            return "1994학년도_2차" if "1994학년도_2차" in folders else None
        if "1994학년도_1차" in folders:
            return "1994학년도_1차"
    if re.search(r"korA|_A형|A형", blob) and f"{year}학년도_A형" in folders:
        if "화법" not in blob and "매체" not in blob:
            return f"{year}학년도_A형"
    if re.search(r"korB|_B형|B형", blob) and f"{year}학년도_B형" in folders:
        if "화법" not in blob and "매체" not in blob:
            return f"{year}학년도_B형"
    candidates = [f"{year}학년도", f"{year}학년도_A형", f"{year}학년도_B형"]
    hits = [c for c in candidates if c in folders]
    if len(hits) == 1:
        return hits[0]
    if f"{year}학년도" in folders:
        return f"{year}학년도"
    return None


def main() -> None:
    folders = existing_exam_folders()
    ebsi = collect_ebsi()
    savetest = collect_savetest()
    # prefer EBSi; savetest fills gaps
    covered = set()
    merged: list[dict] = []
    for item in ebsi:
        folder = resolve_folder(item, folders)
        item["folder"] = folder
        key = (folder, item.get("elective"), item.get("source"))
        merged.append(item)
        if folder:
            covered.add((folder, item.get("elective") or "공통"))
    for item in savetest:
        folder = resolve_folder(item, folders)
        item["folder"] = folder
        elec = item.get("elective") or "공통"
        # skip if EBSi already has this (folder, elective)
        if folder and (folder, elec) in covered:
            # still allow savetest if elective-specific file and covered is only 공통
            continue
        merged.append(item)
        if folder:
            covered.add((folder, elec))

    print("== 다운로드 ==")
    downloaded = []
    seen_urls = set()
    for item in merged:
        if not item.get("folder"):
            print(f"  skip unmapped: {item.get('title')}")
            continue
        if item["url"] in seen_urls:
            continue
        seen_urls.add(item["url"])
        path = download_pdf(item)
        if path:
            item["local"] = str(path)
            downloaded.append(item)
        time.sleep(0.1)

    print("== 추출·연결 ==")
    stats = attach_all(downloaded)
    manifest = {
        "ebsi": [
            {k: v for k, v in x.items() if k != "local"}
            for x in ebsi
        ],
        "savetest": [
            {k: v for k, v in x.items() if k not in ("local",)}
            for x in savetest
        ],
        "downloaded": [
            {
                "folder": x.get("folder"),
                "elective": x.get("elective"),
                "source": x.get("source"),
                "title": x.get("title"),
                "file": x.get("local"),
            }
            for x in downloaded
        ],
        "stats": stats,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", MANIFEST)


if __name__ == "__main__":
    main()
