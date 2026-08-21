#!/usr/bin/env python3
"""Build a passage-level folder tree from official KICE CSAT Korean/language PDFs.

Source: 한국교육과정평가원 수능 기출문제 게시판 (suneung.re.kr)
"""

from __future__ import annotations

import json
import re
import subprocess
import zipfile
from dataclasses import dataclass, field
from multiprocessing import Pool
from pathlib import Path

import pymupdf
from PIL import Image

ROOT = Path("/workspace/수능_언어영역")
RAW = Path("/tmp/suneung-pdfs")
OCR_CACHE = Path("/tmp/suneung-ocr")
TEXT_CACHE = Path("/tmp/suneung-text")
OUT = ROOT / "지문"

CIRCLED = {"①": "1", "②": "2", "③": "3", "④": "4", "⑤": "5"}
CIRCLED_REV = {v: k for k, v in CIRCLED.items()}

GROUP_RE = re.compile(r"\[(\d+)\s*[～~∼〜\-－—]\s*(\d+)\]")
Q_RE = re.compile(
    r"(?m)^[ \t]*(\d{1,2})[ \t]*[\.．][ \t]*(?:[\(（]\s*물음\s*[\)）])?[ \t]*"
)
ANSWER_TOKEN = re.compile(r"[①②③④⑤]")


def decode_cp949(name: str) -> str:
    try:
        return name.encode("cp437").decode("cp949")
    except Exception:
        return name


def pick_odd_pdf(unzip_dir: Path) -> Path | None:
    pdfs = list(unzip_dir.glob("*.pdf"))
    if not pdfs:
        pdfs = list(unzip_dir.rglob("*.pdf"))
    if not pdfs:
        return None
    scored = []
    for p in pdfs:
        n = decode_cp949(p.name)
        score = 0
        if "홀" in n:
            score += 10
        if "짝" in n:
            score -= 10
        scored.append((score, p.stat().st_size, p))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return scored[0][2]


def ensure_unzipped() -> None:
    for z in RAW.glob("*/*.zip"):
        dest = z.parent / (z.stem + "_unzipped")
        dest.mkdir(exist_ok=True)
        if any(dest.glob("*.pdf")) or any(dest.rglob("*.pdf")):
            continue
        with zipfile.ZipFile(z) as zf:
            zf.extractall(dest)


EXAMS = [
    {
        "folder": "1994학년도_1차",
        "year": 1994,
        "subject": "언어",
        "problem": RAW / "1994_problem" / "1994년1차언어.pdf",
        "answer": RAW / "1994_answer" / "1994년1차언어답안.pdf",
        "note": "1994학년도 대학수학능력시험 1차 (1993.8.20 시행) 언어 영역",
    },
    {
        "folder": "1994학년도_2차",
        "year": 1994,
        "subject": "언어",
        "problem": RAW / "1994_problem" / "1994년2차언어.pdf",
        "answer": RAW / "1994_answer" / "1994년2차언어답안.pdf",
        "note": "1994학년도 대학수학능력시험 2차 (1993.11.22 시행) 언어 영역",
    },
]

for year, fname, aname in [
    (1995, "1995년언어공통.pdf", "1995년언어공통답안.pdf"),
    (1996, "1996년언어공통.pdf", "1996년언어공통답안.pdf"),
    (1997, "1997년언어공통.pdf", "1997년언어공통답안.pdf"),
    (1998, "1998년언어공통.pdf", "1998년언어공통답안.pdf"),
]:
    EXAMS.append(
        {
            "folder": f"{year}학년도",
            "year": year,
            "subject": "언어",
            "problem": RAW / f"{year}_problem" / fname,
            "answer": RAW / f"{year}_answer" / aname,
            "note": f"{year}학년도 대학수학능력시험 언어 영역 (공통)",
        }
    )

EXAMS += [
    {
        "folder": "1999학년도",
        "year": 1999,
        "subject": "언어",
        "problem": RAW / "1999_problem" / "A991.pdf",
        "answer": RAW / "1999_answer" / "Z991_정답전체.pdf",
        "note": "1999학년도 대학수학능력시험 언어 영역 (공통, 인문계 수록본)",
    },
    {
        "folder": "2000학년도",
        "year": 2000,
        "subject": "언어",
        "problem": RAW / "2000_problem" / "A20001.pdf",
        "answer": RAW / "2000_answer" / "Z2000_답안전체.pdf",
        "note": "2000학년도 대학수학능력시험 언어 영역 (공통, 인문계 수록본)",
    },
    {
        "folder": "2001학년도",
        "year": 2001,
        "subject": "언어",
        "problem": RAW / "2001_problem" / "bmk00p.pdf",
        "answer": RAW / "2001_problem" / "bmk00dap.pdf",
        "note": "2001학년도 대학수학능력시험 언어 영역 (공통)",
    },
    {
        "folder": "2002학년도",
        "year": 2002,
        "subject": "언어",
        "problem": RAW / "2002_problem" / "2002언어.pdf",
        "answer": RAW / "2002_answer" / "2002언어정답.pdf",
        "note": "2002학년도 대학수학능력시험 언어 영역 (공통)",
    },
    {
        "folder": "2003학년도",
        "year": 2003,
        "subject": "언어",
        "problem": RAW / "2003_problem" / "2003언어.pdf",
        "answer": RAW / "2003_answer" / "2003언어정답.pdf",
        "note": "2003학년도 대학수학능력시험 언어 영역 (공통)",
    },
    {
        "folder": "2004학년도",
        "year": 2004,
        "subject": "언어",
        "problem": RAW / "2004_problem" / "2004언어영역.pdf",
        "answer": RAW / "2004_answer" / "2004언어정답.pdf",
        "note": "2004학년도 대학수학능력시험 언어 영역 (공통, 인문계 수록본)",
    },
    {
        "folder": "2005학년도",
        "year": 2005,
        "subject": "언어",
        "problem": RAW / "2005_problem" / "2005언어영역.pdf",
        "answer": RAW / "2005_answer" / "2005언어정답.pdf",
        "note": "2005학년도 대학수학능력시험 언어 영역",
    },
    {
        "folder": "2006학년도",
        "year": 2006,
        "subject": "언어",
        "problem": RAW / "2006_problem" / "2006언어영역.pdf",
        "answer": RAW / "2006_answer" / "2006언어정답.pdf",
        "note": "2006학년도 대학수학능력시험 언어 영역",
    },
    {
        "folder": "2007학년도",
        "year": 2007,
        "subject": "언어",
        "problem": RAW / "2007_problem" / "언어영역-홀수.pdf",
        "answer": RAW / "2007_answer" / "언어영역_홀수_정답.pdf",
        "note": "2007학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2008학년도",
        "year": 2008,
        "subject": "언어",
        "problem": RAW / "2008_problem" / "언어문제_홀수_.pdf",
        "answer": RAW / "2008_answer" / "언어정답.pdf",
        "note": "2008학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2009학년도",
        "year": 2009,
        "subject": "언어",
        "problem": RAW / "2009_problem" / "언어영역_홀수_.pdf",
        "answer": RAW / "2009_answer" / "언어영역_홀수형_정답.pdf",
        "note": "2009학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2010학년도",
        "year": 2010,
        "subject": "언어",
        "problem": RAW / "2010_problem" / "언어_홀수형_.pdf",
        "answer": RAW / "2010_answer" / "10언어정답표_홀수형_.pdf",
        "note": "2010학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2011학년도",
        "year": 2011,
        "subject": "언어",
        "problem": RAW / "2011_problem" / "언어영역-홀수형.pdf",
        "answer": RAW / "2011_answer" / "언어영역-홀수형_정답표.pdf",
        "note": "2011학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2012학년도",
        "year": 2012,
        "subject": "언어",
        "problem": RAW / "2012_problem" / "언어홀수형.pdf",
        "answer": RAW / "2012_answer" / "언어홀수형정답.pdf",
        "note": "2012학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2013학년도",
        "year": 2013,
        "subject": "언어",
        "problem": RAW / "2013_problem" / "2013_수능_언어홀수형문제.pdf",
        "answer": RAW / "2013_answer" / "2013_수능_언어홀수형정답.pdf",
        "note": "2013학년도 대학수학능력시험 언어 영역 (홀수형)",
    },
    {
        "folder": "2014학년도_A형",
        "year": 2014,
        "subject": "국어",
        "problem": RAW / "2014_problem" / "국어A형-홀수형_문제지.pdf",
        "answer": RAW / "2014_answer" / "정답표_국어_A형_홀수형.pdf",
        "note": "2014학년도 대학수학능력시험 국어 영역 A형 (홀수형)",
    },
    {
        "folder": "2014학년도_B형",
        "year": 2014,
        "subject": "국어",
        "problem": RAW / "2014_problem" / "국어B형-홀수형_문제지.pdf",
        "answer": RAW / "2014_answer" / "정답표_국어_B형_홀수형.pdf",
        "note": "2014학년도 대학수학능력시험 국어 영역 B형 (홀수형)",
    },
    {
        "folder": "2015학년도_A형",
        "year": 2015,
        "subject": "국어",
        "problem": RAW / "2015_problem" / "국어영역A형-홀수.pdf",
        "answer": RAW / "2015_answer" / "정답표_2015_수능_국어A_홀수.pdf",
        "note": "2015학년도 대학수학능력시험 국어 영역 A형 (홀수형)",
    },
    {
        "folder": "2015학년도_B형",
        "year": 2015,
        "subject": "국어",
        "problem": RAW / "2015_problem" / "국어영역B형-홀수.pdf",
        "answer": RAW / "2015_answer" / "정답표_2015_수능_국어B_홀수.pdf",
        "note": "2015학년도 대학수학능력시험 국어 영역 B형 (홀수형)",
    },
    {
        "folder": "2016학년도_A형",
        "year": 2016,
        "subject": "국어",
        "problem": RAW / "2016_problem" / "국어_A형_홀수.pdf",
        "answer": RAW / "2016_answer" / "정답표_국어영역.pdf",
        "note": "2016학년도 대학수학능력시험 국어 영역 A형 (홀수형)",
        "answer_filter": "A",
    },
    {
        "folder": "2016학년도_B형",
        "year": 2016,
        "subject": "국어",
        "problem": RAW / "2016_problem" / "국어_B형_홀수.pdf",
        "answer": RAW / "2016_answer" / "정답표_국어영역.pdf",
        "note": "2016학년도 대학수학능력시험 국어 영역 B형 (홀수형)",
        "answer_filter": "B",
    },
]


def zip_exam(year: int, zip_parent: str, unzip_stem: str, answer_name: str) -> dict:
    unzip = RAW / zip_parent / f"{unzip_stem}_unzipped"
    return {
        "folder": f"{year}학년도",
        "year": year,
        "subject": "국어",
        "problem_unzip": unzip,
        "answer": RAW / f"{year}_answer" / answer_name,
        "note": f"{year}학년도 대학수학능력시험 국어 영역 (홀수형)",
    }


EXAMS += [
    zip_exam(2017, "2017_problem", "국어_영역", "정답표_국어.pdf"),
    zip_exam(2018, "2018_problem", "국어", "정답표_국어.pdf"),
    zip_exam(2019, "2019_problem", "국어영역", "국어영역_정답표.pdf"),
    zip_exam(2020, "2020_problem", "국어", "국어_정답표.pdf"),
    zip_exam(2021, "2021_problem", "1교시_국어영역", "1교시_국어영역_정답표.pdf"),
    zip_exam(2022, "2022_problem", "1교시_국어영역_문제지", "1교시_국어영역_정답표.pdf"),
    {
        "folder": "2023학년도",
        "year": 2023,
        "subject": "국어",
        "problem": RAW / "2023_problem" / "1교시_국어영역_문제지.pdf",
        "answer": RAW / "2023_answer" / "1교시_국어영역_정답표.pdf",
        "note": "2023학년도 대학수학능력시험 국어 영역 (홀수형)",
    },
    {
        "folder": "2024학년도",
        "year": 2024,
        "subject": "국어",
        "problem": RAW / "2024_problem" / "국어영역_문제지.pdf",
        "answer": RAW / "2024_answer" / "국어영역_정답표.pdf",
        "note": "2024학년도 대학수학능력시험 국어 영역 (홀수형)",
    },
    {
        "folder": "2025학년도",
        "year": 2025,
        "subject": "국어",
        "problem": RAW / "2025_problem" / "국어영역_문제지_홀수형.pdf",
        "answer": RAW / "2025_answer" / "국어영역_정답표.pdf",
        "note": "2025학년도 대학수학능력시험 국어 영역 (홀수형)",
    },
    {
        "folder": "2026학년도",
        "year": 2026,
        "subject": "국어",
        "problem": RAW / "2026_problem" / "국어영역_문제지.pdf",
        "answer": RAW / "2026_answer" / "국어영역_정답표.pdf",
        "note": "2026학년도 대학수학능력시험 국어 영역 (홀수형)",
    },
]


def page_text_columns(page) -> str:
    """Read left column then right column so 2단 시험지 지문이 섞이지 않게 한다."""
    blocks = page.get_text("blocks") or []
    raw_fallback = page.get_text("text") or ""
    if not blocks:
        return raw_fallback
    width = float(page.rect.width)
    mid = width * 0.50
    left, right = [], []
    for b in blocks:
        x0, y0, x1, y1, text, *rest = b
        text = (text or "").strip()
        if not text:
            continue
        cx = (x0 + x1) / 2
        item = (y0, x0, text)
        if cx < mid:
            left.append(item)
        else:
            right.append(item)
    left.sort()
    right.sort()
    parts = [t for _, _, t in left] + [t for _, _, t in right]
    joined = "\n".join(parts)
    return joined if joined.strip() else raw_fallback


def native_text(pdf: Path) -> tuple[str, int, int]:
    doc = pymupdf.open(pdf)
    pages = []
    for i, page in enumerate(doc):
        t = page_text_columns(page)
        probe = page.get_text("text") or ""
        head = probe[:160].replace(" ", "")
        if i > 0 and "짝수형" in head and "홀수형" not in head:
            break
        if i >= 20 and doc.page_count >= 36 and "짝수형" in probe[:200]:
            break
        pages.append(t)
    full = "\n".join(pages)
    return full, doc.page_count, len(full)


def ocr_page_image(page, dpi: int = 120) -> str:
    import tempfile

    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    w, h = img.size
    mid = w // 2
    parts = []
    for box in ((0, 0, mid, h), (mid, 0, w, h)):
        crop = img.crop(box)
        path = None
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            path = tmp.name
            crop.save(path)
        try:
            txt = subprocess.check_output(
                ["tesseract", path, "stdout", "-l", "kor", "--psm", "6", "--oem", "1"],
                stderr=subprocess.DEVNULL,
                timeout=12,
            ).decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            txt = ""
        finally:
            if path:
                Path(path).unlink(missing_ok=True)
        parts.append(txt)
    return "\n".join(parts)


def ocr_pdf(pdf: Path, cache_key: str) -> str:
    OCR_CACHE.mkdir(parents=True, exist_ok=True)
    cache = OCR_CACHE / f"{cache_key}.txt"
    if cache.exists() and cache.stat().st_size > 500:
        return cache.read_text(encoding="utf-8")
    doc = pymupdf.open(pdf)
    n = doc.page_count
    chunks = []
    for i, page in enumerate(doc):
        probe = page.get_text("text") or ""
        if i > 0 and n >= 36 and "짝수형" in probe[:200] and "홀수형" not in probe[:80]:
            break
        if i >= 20 and n >= 36:
            break
        chunks.append(i)
    texts = []
    for i in chunks:
        print(f"    OCR {cache_key} p{i+1}/{len(chunks)}", flush=True)
        texts.append(ocr_page_image(doc[i]))
    full = "\n".join(texts)
    cache.write_text(full, encoding="utf-8")
    return full


def _ocr_page_job(args):
    pdf, i, dpi = args
    doc = pymupdf.open(pdf)
    print(f"    OCR {Path(pdf).name} p{i+1}", flush=True)
    return i, ocr_page_image(doc[i], dpi)


def extract_exam_text(exam: dict) -> tuple[str, str]:
    pdf = exam.get("problem")
    if pdf is None and exam.get("problem_unzip"):
        pdf = pick_odd_pdf(exam["problem_unzip"])
        exam["problem"] = pdf
    if pdf is None or not Path(pdf).exists():
        raise FileNotFoundError(exam["folder"])
    pdf = Path(pdf)
    key = exam["folder"]
    cache = TEXT_CACHE / f"{key}.txt"
    TEXT_CACHE.mkdir(parents=True, exist_ok=True)
    if cache.exists() and cache.stat().st_size > 1000:
        return cache.read_text(encoding="utf-8"), "cache"

    native, pages, chars = native_text(pdf)
    # scanned if almost no text
    if chars < 4000:
        print(f"  [OCR] {key} ({pages} pages, native {chars} chars)")
        text = ocr_pdf(pdf, key)
        method = "ocr"
    else:
        print(f"  [TXT] {key} ({pages} pages, {chars} chars)")
        text = native
        method = "native"
    cache.write_text(text, encoding="utf-8")
    return text, method


def strip_boilerplate(text: str) -> str:
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            keep.append("")
            continue
        if "저작권은 한국교육과정평가원" in s:
            continue
        if s in {
            "홀수형",
            "짝수형",
            "언어 영역",
            "국어 영역",
            "언어영역",
            "국어영역",
            "문제지",
            "1교시",
        }:
            continue
        if re.fullmatch(r"\(?\s*홀수\s*형\s*\)?", s):
            continue
        if re.match(r"^\d{4}학년도 대학수학능력시험", s):
            continue
        if re.fullmatch(r"\d{1,2}", s) and int(s) <= 22:
            continue
        if s in {"(화법과 작문)", "(언어와 매체)", "공통과목", "공통 과목"}:
            keep.append(s)
            continue
        keep.append(line.rstrip())
    # collapse 3+ blank lines
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(keep))
    return out.strip() + "\n"


def split_electives(text: str) -> list[tuple[str, str]]:
    """Split 2022+ papers into 공통 / 화법과작문 / 언어와매체."""
    hwa = re.search(
        r"선택과목\s*[\(｢\[]?\s*화법과\s*작문",
        text,
    )
    eon = re.search(
        r"선택과목\s*[\(｢\[]?\s*언어와\s*매체",
        text,
    )
    if not hwa and not eon:
        return [("공통", text)]
    parts: list[tuple[str, str]] = []
    first = hwa.start() if hwa else (eon.start() if eon else len(text))
    parts.append(("공통", text[:first]))
    if hwa and eon:
        if hwa.start() < eon.start():
            parts.append(("화법과작문", text[hwa.start() : eon.start()]))
            parts.append(("언어와매체", text[eon.start() :]))
        else:
            parts.append(("언어와매체", text[eon.start() : hwa.start()]))
            parts.append(("화법과작문", text[hwa.start() :]))
    elif hwa:
        parts.append(("화법과작문", text[hwa.start() :]))
    elif eon:
        parts.append(("언어와매체", text[eon.start() :]))
    return [(n, t) for n, t in parts if t.strip()]


def classify(instruction: str, passage: str, qtext: str) -> str:
    blob = f"{instruction}\n{passage[:400]}\n{qtext[:200]}"
    if any(k in blob for k in ("듣고 답하", "듣는 내용", "이제 듣기")):
        return "듣기"
    if any(k in blob for k in ("발표", "토의", "토론", "대화", "면접", "라디오", "강연", "회의")):
        if "고쳐" in blob or "초고" in blob:
            return "화법작문"
        return "화법"
    if any(k in blob for k in ("초고", "고쳐 쓰", "건의문", "글쓰기", "작문")):
        return "작문"
    if any(k in blob for k in ("맞춤법", "문법", "음운", "형태소", "매체 자료", "한글 맞춤")):
        return "문법"
    if any(
        k in blob
        for k in (
            "시조",
            "가사",
            "한시",
            "소설",
            "희곡",
            "수필",
            "작품",
            "화자",
            "시인",
            "중모리",
            "사설시조",
        )
    ):
        return "문학"
    if "다음 글을 읽고" in instruction or "윗글" in qtext:
        return "독서"
    if "다음을 읽고" in instruction:
        return "독서"
    return "기타"


@dataclass
class Question:
    number: int
    text: str
    answer: str | None = None
    points: int | None = None


@dataclass
class PassageGroup:
    start: int
    end: int
    instruction: str
    passage: str
    questions: list[Question] = field(default_factory=list)
    section: str = "공통"
    domain: str = "기타"


def parse_questions_in(block: str, start: int, end: int) -> list[Question]:
    matches = list(Q_RE.finditer(block))
    chosen = []
    seen = set()
    for m in matches:
        raw = m.group(1)
        if not raw.isascii() or not raw.isdigit():
            continue
        n = int(raw)
        if n < start or n > end or n in seen or n > 60:
            continue
        chosen.append(m)
        seen.add(n)
    if not chosen:
        return []
    qs = []
    for i, m in enumerate(chosen):
        n = int(m.group(1))
        begin = m.start()
        stop = chosen[i + 1].start() if i + 1 < len(chosen) else len(block)
        body = block[begin:stop].strip()
        pts = None
        pm = re.search(r"\[(\d+)\s*점\]", body)
        if pm:
            pts = int(pm.group(1))
        qs.append(Question(number=n, text=body, points=pts))
    return qs


def parse_section(text: str, section: str) -> list[PassageGroup]:
    text = strip_boilerplate(text)
    groups: list[PassageGroup] = []
    headers = list(GROUP_RE.finditer(text))

    def domain_of(g: PassageGroup) -> str:
        q0 = g.questions[0].text if g.questions else ""
        return classify(g.instruction, g.passage, q0)

    # preamble (듣기 등)
    first_pos = headers[0].start() if headers else len(text)
    preamble = text[:first_pos]
    pre_qs = parse_questions_in(preamble, 1, 10)
    if pre_qs:
        inst = ""
        for line in preamble.splitlines():
            if "듣고" in line or "듣기" in line:
                inst += line + "\n"
        g = PassageGroup(
            start=pre_qs[0].number,
            end=pre_qs[-1].number,
            instruction=inst.strip() or "듣기 문항",
            passage="",
            questions=pre_qs,
            section=section,
        )
        g.domain = domain_of(g)
        groups.append(g)

    for i, m in enumerate(headers):
        a, b = int(m.group(1)), int(m.group(2))
        if a > 60 or b > 60 or a > b:
            continue
        block_start = m.start()
        block_end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        block = text[block_start:block_end]
        after = block[len(m.group(0)) :]
        inst_m = re.match(r"\s*(.{0,120}?답하시오\.?)", after, re.S)
        if inst_m:
            instruction = f"{m.group(0)} {re.sub(r'\s+', ' ', inst_m.group(1)).strip()}"
            remainder = after[inst_m.end() :]
        else:
            first_line = after.splitlines()[0] if after.splitlines() else ""
            instruction = f"{m.group(0)} {first_line.strip()}".strip()
            remainder = "\n".join(after.splitlines()[1:])
        qs = parse_questions_in(remainder if remainder else block, a, b)
        if qs:
            first_q = Q_RE.search(remainder)
            passage = remainder[: first_q.start()].strip() if first_q else remainder.strip()
        else:
            passage = remainder.strip()
        # drop leftover "이제 듣기 문제가 끝났습니다" etc from passage
        g = PassageGroup(
            start=a,
            end=b,
            instruction=instruction.strip(),
            passage=passage,
            questions=qs,
            section=section,
        )
        g.domain = domain_of(g)
        groups.append(g)

    # leftover questions after last group
    if headers:
        tail = text[headers[-1].end() :]
        last_end = groups[-1].end if groups else 0
        extra = parse_questions_in(tail, last_end + 1, 60)
        # only keep those not already captured
        have = {q.number for g in groups for q in g.questions}
        extra = [q for q in extra if q.number not in have]
        if extra:
            g = PassageGroup(
                start=extra[0].number,
                end=extra[-1].number,
                instruction="(지문 없는 문항 묶음)",
                passage="",
                questions=extra,
                section=section,
            )
            g.domain = domain_of(g)
            groups.append(g)

    groups = recover_missing_questions(groups, text, section)
    return groups


def recover_missing_questions(groups: list[PassageGroup], text: str, section: str) -> list[PassageGroup]:
    have = {q.number for g in groups for q in g.questions}
    allq = parse_questions_in(text, 1, 60)
    missing = [q for q in allq if q.number not in have]
    if not missing:
        return groups
    clusters: list[list[Question]] = []
    cur: list[Question] = []
    for q in missing:
        if not cur or q.number == cur[-1].number + 1:
            cur.append(q)
        else:
            clusters.append(cur)
            cur = [q]
    if cur:
        clusters.append(cur)
    for cl in clusters:
        g = PassageGroup(
            start=cl[0].number,
            end=cl[-1].number,
            instruction="(개별 문항)",
            passage="",
            questions=cl,
            section=section,
        )
        q0 = cl[0].text
        g.domain = classify(g.instruction, "", q0)
        groups.append(g)
    groups.sort(key=lambda g: g.start)
    return groups


def parse_answers(pdf: Path | None) -> dict[int, dict]:
    """Return {qnum: {answer, points}} for 홀수형. 35-45 may be list if dual electives."""
    if not pdf or not Path(pdf).exists():
        return {}
    doc = pymupdf.open(pdf)
    raw = "\n".join(page.get_text("text") or "" for page in doc)
    if len(raw.strip()) < 50:
        # try OCR first page
        try:
            raw = ocr_page_image(doc[0], dpi=180)
        except Exception:
            return {}

    # keep only 홀수형 block if both present
    if "짝수" in raw and "홀수" in raw:
        # take from start until 짝수 형 header
        m = re.search(r"\(\s*짝수\s*\)\s*형|짝수\s*형", raw)
        if m and m.start() > 80:
            raw = raw[: m.start()]

    tokens = []
    for tok in re.split(r"\s+", raw):
        tok = tok.strip()
        if not tok:
            continue
        tokens.append(tok)

    triples = []
    i = 0
    while i < len(tokens) - 2:
        n, a, p = tokens[i], tokens[i + 1], tokens[i + 2]
        if n.isascii() and n.isdigit() and a in CIRCLED and p.isascii() and p.isdigit():
            ni, pi = int(n), int(p)
            if 1 <= ni <= 60 and pi <= 3:
                triples.append((ni, CIRCLED[a], pi))
                i += 3
                continue
        i += 1

    result: dict[int, dict] = {}
    for n, a, p in triples:
        rec = {"answer": a, "answer_mark": CIRCLED_REV.get(a, a), "points": p}
        if n in result:
            # elective duplicate
            prev = result[n]
            if not isinstance(prev, dict) or prev.get("alt"):
                result[n].setdefault("alt", []).append(rec)
            else:
                result[n] = {"answer": prev["answer"], "answer_mark": prev["answer_mark"], "points": prev["points"], "alt": [rec]}
        else:
            result[n] = rec
    return result


def attach_answers(groups: list[PassageGroup], answers: dict, elective: str) -> None:
    for g in groups:
        for q in g.questions:
            rec = answers.get(q.number)
            if not rec:
                continue
            if rec.get("alt") and elective == "언어와매체":
                alt = rec["alt"][0]
                q.answer = alt["answer_mark"]
                q.points = q.points or alt["points"]
            else:
                q.answer = rec.get("answer_mark")
                q.points = q.points or rec.get("points")


def slug_domain(d: str) -> str:
    return d


def write_group(exam_dir: Path, idx: int, g: PassageGroup) -> Path:
    qnums = f"{g.start:02d}" if g.start == g.end else f"{g.start:02d}-{g.end:02d}"
    sec = "" if g.section == "공통" else f"_{g.section}"
    name = f"지문{idx:02d}_문항{qnums}_{g.domain}{sec}"
    d = exam_dir / name
    d.mkdir(parents=True, exist_ok=True)
    passage_body = g.passage.strip() or "(이 묶음에는 별도 제시 지문이 없거나, 듣기 자료/보기가 문항에 포함되어 있습니다.)"
    (d / "지문.md").write_text(
        f"# 지문 ({g.instruction})\n\n"
        f"- 문항: {g.start}–{g.end}\n"
        f"- 영역 추정: {g.domain}\n"
        f"- 구성: {g.section}\n\n"
        f"---\n\n{passage_body}\n",
        encoding="utf-8",
    )
    q_parts = [f"# 문제 (문항 {g.start}–{g.end})\n"]
    for q in g.questions:
        q_parts.append(f"\n## {q.number}번")
        if q.points:
            q_parts.append(f"배점: {q.points}점")
        q_parts.append("")
        q_parts.append(q.text)
        if q.answer:
            q_parts.append("")
            q_parts.append(f"**정답:** {q.answer}")
        q_parts.append("")
    (d / "문제.md").write_text("\n".join(q_parts).strip() + "\n", encoding="utf-8")
    meta = {
        "start": g.start,
        "end": g.end,
        "instruction": g.instruction,
        "domain": g.domain,
        "section": g.section,
        "question_count": len(g.questions),
        "answers": {str(q.number): q.answer for q in g.questions if q.answer},
    }
    (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return d


def process_exam(exam: dict) -> dict:
    folder = exam["folder"]
    print(f"== {folder} ==", flush=True)
    text, method = extract_exam_text(exam)
    answers = parse_answers(exam.get("answer"))
    exam_dir = OUT / folder
    exam_dir.mkdir(parents=True, exist_ok=True)
    (exam_dir / "00_원문추출.txt").write_text(text, encoding="utf-8")

    all_groups: list[PassageGroup] = []
    parts = split_electives(text) if exam["year"] >= 2022 else [("공통", text)]
    for section, chunk in parts:
        gs = parse_section(chunk, section)
        attach_answers(gs, answers, section)
        all_groups.extend(gs)

    # write groups
    written = []
    for i, g in enumerate(all_groups, 1):
        d = write_group(exam_dir, i, g)
        written.append(d.name)

    info = [
        f"# {folder}",
        "",
        exam["note"],
        "",
        f"- 과목명: {exam['subject']} 영역",
        f"- 추출 방식: {method}",
        f"- 공식 출처: 한국교육과정평가원 수능 기출문제 (https://www.suneung.re.kr/)",
        f"- 지문 묶음 수: {len(all_groups)}",
        f"- 인식 문항 수: {sum(len(g.questions) for g in all_groups)}",
        f"- 정답 표 매칭: {sum(1 for g in all_groups for q in g.questions if q.answer)}",
        "",
        "## 지문 목록",
        "",
    ]
    for i, g in enumerate(all_groups, 1):
        info.append(
            f"{i:02d}. 문항 {g.start}–{g.end} / {g.domain} / {g.section} / 문제 {len(g.questions)}개"
        )
    info.append("")
    info.append("스캔 시험지는 OCR이라 오자가 있을 수 있습니다. 원문은 `00_원문추출.txt`와 평가원 PDF를 기준으로 하세요.")
    (exam_dir / "00_시험정보.md").write_text("\n".join(info) + "\n", encoding="utf-8")
    return {
        "folder": folder,
        "year": exam["year"],
        "method": method,
        "groups": len(all_groups),
        "questions": sum(len(g.questions) for g in all_groups),
        "answered": sum(1 for g in all_groups for q in g.questions if q.answer),
        "dirs": written,
    }


def tree_lines(path: Path, prefix: str = "") -> list[str]:
    if not path.exists():
        return [prefix + "(폴더 없음)"]
    entries = sorted([p for p in path.iterdir() if p.name != "00_원문추출.txt"], key=lambda p: p.name)
    lines = []
    for i, p in enumerate(entries):
        last = i == len(entries) - 1
        branch = "└── " if last else "├── "
        lines.append(prefix + branch + p.name)
        if p.is_dir():
            ext = "    " if last else "│   "
            # only one more level of files
            kids = sorted(p.iterdir(), key=lambda x: x.name)
            for j, k in enumerate(kids):
                klast = j == len(kids) - 1
                kb = "└── " if klast else "├── "
                lines.append(prefix + ext + kb + k.name)
    return lines


def write_indexes(summaries: list[dict]) -> None:
    readme = f"""# 수능 언어영역·국어 지문 아카이브 (1994–2026)

한국교육과정평가원이 공개한 **대학수학능력시험 언어 영역(1994–2013) / 국어 영역(2014–2026)** 기출 문제지를
지문+문항 묶음 단위로 나눈 폴더 트리입니다.

## 저작권

이 문제지에 관한 저작권은 한국교육과정평가원에 있습니다.
평가원의 허락 없이 문제의 일부 또는 전부를 무단 복제·배포·출판·전자출판하는 행위를 금합니다.

본 자료는 [평가원 수능 기출문제 게시판](https://www.suneung.re.kr/boardCnts/list.do?boardID=1500234&m=0403&s=suneung)에
공개된 PDF를 학습·연구 목적으로 재배열한 것입니다. 원본 PDF가 정본입니다.

## 폴더 구조

```
수능_언어영역/
├── README.md
├── 목록.md
├── 트리.md
├── scripts/build_archive.py
└── 지문/
    ├── 1994학년도_1차/
    │   ├── 00_시험정보.md
    │   ├── 지문01_문항01-05_듣기/
    │   │   ├── 지문.md
    │   │   ├── 문제.md
    │   │   └── meta.json
    │   └── …
    ├── 2014학년도_A형/
    ├── 2016학년도_B형/
    └── 2026학년도/
```

- **1994**: 1차·2차 분리 (그해만 연 2회 시행)
- **2014–2016**: A형·B형 분리
- **2022–2026**: 공통 / 화법과작문 / 언어와매체 문항은 폴더명 접미사로 구분
- 1999–2004 계열별 수록본 중 **언어는 공통**이라 인문계 수록본만 사용

## 추출 방식

- 텍스트 내장 PDF: 직접 추출
- 스캔 PDF (주로 1994–2002, 2006–2009, 2014): Tesseract 한국어 OCR (2단 분할)
- OCR 연도는 오자가 있을 수 있습니다. 각 연도 `00_원문추출.txt`와 평가원 원본을 함께 보세요.

## 통계

| 시험 | 추출 | 지문 묶음 | 인식 문항 | 정답 매칭 |
|------|------|-----------|-----------|-----------|
"""
    for s in summaries:
        readme += f"| {s['folder']} | {s['method']} | {s['groups']} | {s['questions']} | {s['answered']} |\n"
    readme += (
        "\n생성 스크립트: `scripts/build_archive.py`\n"
        "원본 다운로드: 평가원 `boardCnts/fileDown.do`\n"
    )
    (ROOT / "README.md").write_text(readme, encoding="utf-8")

    listing = ["# 시험 목록\n"]
    for s in summaries:
        listing.append(f"## {s['folder']}\n")
        listing.append(f"- 지문 묶음 {s['groups']}개, 문항 {s['questions']}개 ({s['method']})\n")
        for name in s["dirs"]:
            listing.append(f"  - `{name}`")
        listing.append("")
    (ROOT / "목록.md").write_text("\n".join(listing) + "\n", encoding="utf-8")

    tree = ["# 폴더 트리\n", "```", "지문/"]
    for s in summaries:
        tree.append(f"├── {s['folder']}/")
        exam_dir = OUT / s["folder"]
        for line in tree_lines(exam_dir, prefix="│   "):
            tree.append(line)
    tree.append("```\n")
    (ROOT / "트리.md").write_text("\n".join(tree), encoding="utf-8")


def main() -> None:
    ensure_unzipped()
    OUT.mkdir(parents=True, exist_ok=True)
    summaries = []
    # native-text exams first so OCR 대기 중에도 결과가 쌓인다
    ordered = sorted(EXAMS, key=lambda e: (0 if e["year"] >= 2015 and e["year"] != 2014 else 1, e["year"], e["folder"]))
    for exam in ordered:
        try:
            summaries.append(process_exam(exam))
        except Exception as e:
            print(f"FAIL {exam['folder']}: {e}")
            summaries.append(
                {
                    "folder": exam["folder"],
                    "year": exam["year"],
                    "method": "fail",
                    "groups": 0,
                    "questions": 0,
                    "answered": 0,
                    "dirs": [],
                    "error": str(e),
                }
            )
    summaries.sort(key=lambda s: s["folder"])
    write_indexes(summaries)
    (ROOT / "build_summary.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("DONE", len(summaries), "exams")


if __name__ == "__main__":
    main()
