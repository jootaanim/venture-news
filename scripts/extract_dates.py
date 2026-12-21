"""출자사업 공고문 첨부파일(PDF·한글 hwp/hwpx·워드 docx/doc)에서 접수마감·심사·선정발표 일정을 뽑아 data/events.json에 저장한다.

원칙
- 공고문에 날짜(연·월·일)가 적혀 있을 때만 기록한다. "12월 중"처럼 일이 없으면 추정하지 않고 비워 둔다(미정).
- 날짜마다 근거 문장(evidence)과 파일명을 같이 남긴다.
- robots.txt와 Crawl-delay를 지키고, 정직한 User-Agent를 쓰며, 인증서 검증을 끄지 않는다.
- 한국벤처투자는 robots.txt가 첨부 다운로드 경로를 막고 서버도 직접 다운로드를 거절하므로 받지 않는다.
  대신 같은 공고가 올라오는 한국벤처캐피탈협회(KVCA) 출자공고 게시판에서 그 공고의 첨부문서를 받아 읽는다.
- PDF 원문은 저장하지 않고, 추출한 일정과 짧은 근거 문장만 저장한다.

공고문의 일정은 두 가지 모양으로 적힌다.
  A) "접수일시 ◦ 2026년 10월 1일 (목) 16:00까지"      (항목 → 날짜)
  B) "'26.12.02(수) 제안서 접수 10:00~16:00"          (일정표: 날짜 → 내용)
두 모양을 모두 읽고, 같은 종류의 일정은 문서에서 가장 먼저 나온 것 하나만 쓴다.
"""
import argparse
import difflib
import html as html_lib
import io
import json
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import struct
import zipfile
import zlib

import olefile
import requests
from pypdf import PdfReader

from cabundle import ca_bundle

CA = ca_bundle()  # 중간 인증서를 빠뜨린 서버(수출입은행·신한벤처투자)도 검증을 켠 채 접속

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "events.json"
CACHE = ROOT / ".cache" / "pdf_text"
UA = "venture-news-bot/0.1"
SKIP_HOSTS = {
    "www.kvic.or.kr": "robots.txt가 첨부 다운로드 경로를 막고 서버도 직접 다운로드를 거절함",
}
# robots.txt로는 막혀 있지만 기관에서 첨부파일 수집까지 허용 답변을 받은 곳(docs/수집허용.md). robots 확인 대신 이 기록을 따른다.
PERMITTED_HOSTS = {"www.ibk.co.kr": 3.0, "www.apfs.kr": 3.0}  # 값: 요청 간격(초)
TARGET_CATEGORIES = {"출자계획", "선정공고"}
DOC_EXT = (".pdf", ".hwp", ".hwpx", ".docx", ".doc")  # 공고문으로 읽는 첨부파일 종류(PDF·한글·워드)
def bare_name(name):
    """'공고문.pdf (76 KB)'처럼 뒤에 붙은 파일 크기 표기를 떼어 낸 파일 이름."""
    return re.sub(r"\s*\(\s*[\d.,]+\s*[KMG]?B\s*\)\s*$", "", name, flags=re.I)


SKIP_NAME = re.compile(r"서식|양식|매뉴얼|신청서|제출서류|질의|FAQ|안내문|동의서", re.I)

DATE_FULL = re.compile(r"(20\d\d)\s*[.\-년]\s*(\d{1,2})\s*[.\-월]\s*(\d{1,2})\s*일?")
DATE_APOS = re.compile(r"[‘’'ʼ´`]\s?(\d{2})\s*[.\-]\s*(\d{1,2})\s*[.\-]\s*(\d{1,2})")  # '26.12.02
DATE_SHORT = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")

# 종류별 키워드. 접수는 '제안서 접수', '접수일시'처럼 일정을 가리키는 말만 인정한다.
KINDS = {
    # 공고문마다 '접수일시', '접수일', '접수기간', '접수마감'처럼 표기가 달라서 모두 접수마감 일정으로 본다.
    # 단, '제안서 접수일 현재'처럼 기준일을 뜻하는 말은 일정이 아니다.
    "접수마감": re.compile(r"((제안서|서류)\s*)?(접수|제출)\s*(일시|일자|일정|기간|마감|기한|일)(?!\s*(현재|기준))|접수\s*마감\s*(시한|일시|일자|일)?|마감\s*시한|제안서?\s*(접수|제출)(?!처|방법)"),
    "서류심사": re.compile(r"서류\s*(심사|평가)"),
    "PT심사": re.compile(r"(PT|P\.T|구술|발표)\s*(심사|평가)|현장\s*실사|면접\s*(심사|평가)"),
    "선정발표": re.compile(r"(최종\s*)?선정\s*(결과)?\s*(발표|통보|통지)|결과\s*발표|심사\s*결과\s*발표"),
}
BAD_GAP = re.compile(r"기준|현재|작성|공시|일\s*자|내\s*용|비\s*고|→|[①-⑩]")
FLOW_ARROW = re.compile(r"→")
MAX_GAP_A = 35   # 키워드 뒤 날짜까지 허용 거리
MAX_GAP_B = 18   # 날짜 뒤 키워드까지 허용 거리


def robots_for(url, cache={}):
    p = urlparse(url)
    base = f"{p.scheme}://{p.netloc}"
    if base in cache:
        return cache[base]
    rp = RobotFileParser()
    cache[base] = False  # 확인 실패 = 안전하게 받지 않음
    for attempt in range(3):  # 연결을 자주 끊는 서버(수출입은행)가 있어 몇 번 다시 시도한다
        try:
            s = requests.Session()
            if p.netloc == "www.kpasset.go.kr":  # 우정사업본부: 구형 암호군만 지원(인증서 검증은 유지)
                from collect_koreapost import LegacyTLS
                s.mount("https://", LegacyTLS())
            r = s.get(base + "/robots.txt", headers={"User-Agent": UA}, timeout=20, verify=CA)
        except requests.RequestException:
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 200 and "<html" not in r.text[:300].lower():
            rp.parse(r.text.splitlines())
            cache[base] = rp
        else:
            cache[base] = None  # robots.txt 없음 = 제한 없음
        break
    return cache[base]


def crawl_delay(rp):
    if rp:
        d = rp.crawl_delay(UA)
        if d:
            return float(d)
    return 1.5


def fetch_pdf(item, att, last_hit):
    url = att["url"]
    host = urlparse(url).netloc
    if host in SKIP_HOSTS:
        return None, "skipped", SKIP_HOSTS[host]
    if host in PERMITTED_HOSTS:
        rp = None
    else:
        rp = robots_for(url)
    if rp is False:
        return None, "skipped", "robots.txt를 확인하지 못함"
    if rp and not rp.can_fetch(UA, url):
        return None, "skipped", "robots.txt가 이 경로를 막음"
    gap = PERMITTED_HOSTS.get(host) or crawl_delay(rp)
    wait = gap - (time.time() - last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    s = requests.Session()
    s.headers["User-Agent"] = UA
    s.verify = CA
    if host == "www.kpasset.go.kr":  # 우정사업본부: 구형 암호군만 지원. 인증서 검증은 그대로 두고 암호군만 낮춘다
        from collect_koreapost import LegacyTLS
        s.mount("https://", LegacyTLS())
    headers = {"Referer": item["url"]}  # 공지 페이지에서 링크를 누른 것과 같은 정상 흐름
    for attempt in range(2):
        try:
            if att.get("post"):  # 기업은행처럼 POST로만 내려주는 첨부파일
                r = s.post(url, data=att["post"], headers=headers, timeout=60)
            else:
                r = s.get(url, headers=headers, timeout=60)
            last_hit[host] = time.time()
            if doc_kind(r.content):
                return r.content, "ok", ""
            if attempt == 0:  # 세션 쿠키가 필요한 사이트: 공지 페이지를 먼저 열고 한 번만 다시 시도
                time.sleep(crawl_delay(rp))
                s.get(item["url"], timeout=30)
                last_hit[host] = time.time()
        except requests.RequestException as e:
            return None, "download_failed", type(e).__name__
    return None, "download_failed", "문서가 아닌 응답(접근 거절 가능성)"


def doc_kind(b):
    """내려받은 내용이 PDF / HWP(한글 5.x) / HWPX 중 무엇인지 파일 머리말로 판별한다. 아니면 None."""
    if b[:4] == b"%PDF":
        return "pdf"
    if b[:8] == bytes.fromhex("D0CF11E0A1B11AE1"):
        try:
            ole = olefile.OleFileIO(io.BytesIO(b))
        except Exception:
            return None
        if ole.exists("FileHeader"):
            return "hwp"
        if ole.exists("WordDocument"):
            return "doc"
        return None
    if b[:2] == b"PK":
        try:
            names = zipfile.ZipFile(io.BytesIO(b)).namelist()
        except zipfile.BadZipFile:
            return None
        if any(n.startswith("Contents/") for n in names):
            return "hwpx"
        if "word/document.xml" in names:
            return "docx"
        return None
    return None


def pdf_text(data):
    reader = PdfReader(io.BytesIO(data))
    # 한글(HWP)에서 만든 PDF는 글자 사이 공백을 NUL(\x00)로 넣기도 한다(IBK자산운용 공고문).
    # 날짜 정규식이 '2026년 12월 7일'을 읽을 수 있게 공백으로 바꾼다.
    text = "\n".join((p.extract_text() or "") for p in reader.pages)
    return text.replace("\x00", " "), len(reader.pages)


def hwp_text(data):
    """한글(.hwp, 5.x) 본문 글자를 뽑는다. 암호가 걸린 문서는 읽지 않는다."""
    ole = olefile.OleFileIO(io.BytesIO(data))
    header = ole.openstream("FileHeader").read()
    flags = struct.unpack("<I", header[36:40])[0]
    if flags & 2:
        raise ValueError("암호화된 문서")
    compressed = bool(flags & 1)
    sections = sorted(
        ("/".join(p) for p in ole.listdir() if len(p) == 2 and p[0] == "BodyText" and p[1].startswith("Section")),
        key=lambda s: int(re.sub(r"\D", "", s) or 0),
    )
    out = []
    for sec in sections:
        raw = ole.openstream(sec).read()
        if compressed:
            raw = zlib.decompress(raw, -15)
        pos = 0
        while pos + 4 <= len(raw):
            h = struct.unpack("<I", raw[pos: pos + 4])[0]
            tag, size = h & 0x3FF, (h >> 20) & 0xFFF
            pos += 4
            if size == 0xFFF:
                size = struct.unpack("<I", raw[pos: pos + 4])[0]
                pos += 4
            payload = raw[pos: pos + size]
            pos += size
            if tag != 67:  # HWPTAG_PARA_TEXT
                continue
            s, i = [], 0
            while i + 1 < len(payload):
                ch = struct.unpack("<H", payload[i: i + 2])[0]
                if ch in (10, 13):
                    s.append("\n"); i += 2
                elif ch < 32 and ch not in (0, 24, 25, 26, 27, 28, 29, 30, 31):
                    i += 16  # 표·그림 등 확장 컨트롤은 8글자(16바이트)를 차지한다
                elif ch < 32:
                    i += 2
                else:
                    s.append(chr(ch)); i += 2
            out.append("".join(s))
    return "\n".join(out), None


def hwpx_text(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    parts = sorted(n for n in z.namelist() if re.match(r"Contents/section\d+\.xml", n))
    txt = []
    for n in parts:
        xml = z.read(n).decode("utf-8", "replace")
        txt.append(re.sub(r"<[^>]+>", " ", re.sub(r"</hp:p>", "\n", xml)))
    return "\n".join(txt), None


def docx_text(data):
    """워드(.docx) 본문 글자. 문단(</w:p>)과 표 칸(</w:tc>)마다 줄을 바꾼다."""
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "replace")
    xml = re.sub(r"</w:p>|</w:tc>", "\n", xml)
    xml = re.sub(r"<w:tab/>", " ", xml)
    return re.sub(r"<[^>]+>", "", xml), None


def word97_text(data):
    """옛 워드(.doc) 본문 글자. 정확한 구조 해석 대신 본문 스트림에서 UTF-16 글자 덩어리를 모은다."""
    ole = olefile.OleFileIO(io.BytesIO(data))
    raw = ole.openstream("WordDocument").read()
    runs = re.findall(r"(?:[\x20-\x7e·‘-”　-〿가-힣！-～\r\n\t]){4,}",
                      raw.decode("utf-16le", "ignore"))
    return "\n".join(runs).replace("\r", "\n"), None


def doc_text(data):
    kind = doc_kind(data)
    if kind == "docx":
        return docx_text(data)
    if kind == "doc":
        return word97_text(data)
    if kind == "pdf":
        return pdf_text(data)
    if kind == "hwp":
        return hwp_text(data)
    if kind == "hwpx":
        return hwpx_text(data)
    raise ValueError("지원하지 않는 문서")


def find_dates(flat, published):
    """문서 전체에서 날짜를 위치 순으로 찾는다. [(date, start, end)]"""
    pub = datetime.strptime(published, "%Y-%m-%d").date()
    found, spans = [], []

    def add(y, mo, d, m):
        try:
            found.append((date(y, mo, d), m.start(), m.end()))
            spans.append((m.start(), m.end()))
        except ValueError:
            pass

    for m in DATE_FULL.finditer(flat):
        add(int(m.group(1)), int(m.group(2)), int(m.group(3)), m)
    for m in DATE_APOS.finditer(flat):
        if not any(a <= m.start() < b or a < m.end() <= b for a, b in spans):
            add(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)), m)
    for m in DATE_SHORT.finditer(flat):
        if any(a <= m.start() < b for a, b in spans):
            continue
        y, mo, d = pub.year, int(m.group(1)), int(m.group(2))
        try:
            dt = date(y, mo, d)
            if dt < pub - timedelta(days=30):
                dt = date(y + 1, mo, d)
            add(dt.year, dt.month, dt.day, m)
        except ValueError:
            pass
    found.sort(key=lambda x: x[1])
    return found


def extract_events(text, published):
    pub = datetime.strptime(published, "%Y-%m-%d").date()
    flat = re.sub(r"\s+", " ", text)
    # 일정은 공고일 이후여야 한다. 공고일 이전 날짜는 작성기준일 등 다른 날짜다.
    dates = [d for d in find_dates(flat, published) if pub <= d[0] <= pub + timedelta(days=365)]
    cands = {k: [] for k in KINDS}  # 종류 -> [(위치, 날짜, 근거)]

    for kind, rx in KINDS.items():
        for m in rx.finditer(flat):
            # 선정 절차를 나열한 화살표 문장(공고→접수→심사→…)은 일정이 아니다.
            near = flat[max(0, m.start() - 3): m.end() + 3]
            if FLOW_ARROW.search(near):
                continue
            # A) 키워드 뒤에 날짜
            for dt, s, e in dates:
                if s < m.end():
                    continue
                gap = flat[m.end(): s]
                if len(gap) > MAX_GAP_A:
                    break
                if BAD_GAP.search(gap):
                    break
                end = (dt, s, e)
                # 범위(~)면 뒤쪽 날짜가 마감
                nxt = next((x for x in dates if x[1] > e), None)
                if nxt and re.fullmatch(r"[^0-9]{0,24}?[~∼～\-–—][^0-9]{0,6}", flat[e: nxt[1]]):
                    end = nxt
                cands[kind].append((m.start(), end[0], flat[m.start(): end[2]]))
                break
        # B) 날짜 뒤에 키워드(일정표 한 줄)
        for idx, (dt, s, e) in enumerate(dates):
            seg = flat[e: e + MAX_GAP_B + 25]
            km = rx.search(seg)
            if not km or km.start() > MAX_GAP_B:
                continue
            gap = seg[: km.start()]
            if BAD_GAP.search(gap) or re.search(r"20\d\d|[‘’'`]\s?\d{2}\s*\.", gap):
                continue  # 사이에 다른 날짜가 끼면 그 날짜의 내용이다
            if FLOW_ARROW.search(flat[max(0, e - 3): e + km.end() + 3]):
                continue
            cands[kind].append((s, dt, flat[s: e + km.end()]))

    events = []
    for kind, lst in cands.items():
        if not lst:
            continue
        lst.sort(key=lambda x: x[0])
        pos, dt, ev = lst[0]
        events.append({"type": kind, "date": dt.isoformat(), "evidence": ev.strip()[:110]})
    # 심사·발표는 접수마감보다 뒤여야 한다. 같은 날이거나 앞서면 표 머리글을 잘못 읽은 것이다.
    due = next((e["date"] for e in events if e["type"] == "접수마감"), None)
    if due:
        events = [e for e in events if e["type"] == "접수마감" or e["date"] > due]
    return events


# 출자계획 공고문에서 이번 출자사업의 총 출자(위탁운용) 금액을 읽는다. 단위는 억 원.
# '위탁운용 총액 : 총 6,950억원', '출자 규모 · 총 600억원 이내', 또는 줄 머리의 '◦ 총 2,000억원 이내'처럼
# '총 …억원'으로 적힌 첫 금액만 쓴다. 약정총액·제작비·조성 목표·펀드당 금액 같은 다른 숫자는 쓰지 않는다.
_NUM = r"(?:(?P<jo>\d[\d,]*(?:\.\d+)?)\s*조\s*)?(?P<eok>\d[\d,]*(?:\.\d+)?)\s*억\s*원"
AMT_LABELED = re.compile(r"(?m)(위탁\s*운용\s*(총액|금액)|출자\s*(예정\s*)?(규모|금액|총액)|본회\s*출자\s*규모|^[ \t]*금\s*액)[^\n]{0,30}?총\s*" + _NUM)
AMT_BULLET = re.compile(r"(?m)^[ \t]*[◦ㅇ○•·Ÿ\-□▪▶►▷]?[ \t]*총\s*" + _NUM + r"\s*(이내|내외)?")
# '…블라인드펀드에 총 500억원 이내'처럼 문장 가운데 적힌 경우
AMT_INLINE = re.compile(r"(펀드|분야|계정)에\s*총\s*" + _NUM + r"\s*(이내|내외)")
AMT_NOT = re.compile(r"약정\s*총액|제작비|조성\s*목표|펀드당|운용사당|각\s*사당|투자금액")


def find_amount(text):
    for rx in (AMT_LABELED, AMT_BULLET, AMT_INLINE):
        for m in rx.finditer(text):
            ctx = text[max(0, m.start() - 30):m.end()]
            if AMT_NOT.search(ctx):
                continue
            jo, eok = m.group("jo"), m.group("eok")
            v = float(eok.replace(",", "")) + (float(jo.replace(",", "")) * 10000 if jo else 0)
            if v > 0:
                out = {"amount": v, "amount_ev": " ".join(m.group(0).split())[:80]}
                # '(주관기관별 각 1,500억원)'처럼 공동 주관기관이 나눠 맡는 금액이 함께 적힌 경우
                e = re.match(r"[^\n]{0,10}?주관\s*기관\s*별\s*각\s*" + _NUM, text[m.end():])
                if e:
                    out["amount_each"] = float(e.group("eok").replace(",", "")) + (float(e.group("jo").replace(",", "")) * 10000 if e.group("jo") else 0)
                return out
    return find_amount_loose(text)


# '총'이 없는 표기: '위탁운용금액 : 200억원 이내', '◦ 출자 규모 : 1,163억원', '출자금액 ㅇ 200억원'
AMT_LABELED2 = re.compile(r"(?m)(위탁\s*운용\s*(총액|금액)|출자\s*(예정\s*)?(규모|금액|총액)|^[ 	]*금\s*액)[ 	]*[:：]?[ \t]*[◦ㅇ○•·\-□▪]?[ \t]*(\n[ \t]*[◦ㅇ○•·\-□▪]?[ \t]*)?" + _NUM + r"\s*(이내|내외)?")
# 펀드별 줄: '○ 「IBK 혁신성장펀드 3호」 : 900억원 이내', '▪ IBK 생산적금융펀드 1호 : 350억원 이내' → 서로 다른 펀드만 더한다
AMT_FUNDLINE = re.compile(r"(?m)^[ 	]*(금\s*액[ 	]*)?[◦ㅇ○•·\-□▪][ 	]*「?(?P<name>[^\n:：」]{2,40}?(펀드|모펀드)[^\n:：」]{0,10})」?[ 	]*[:：][ 	]*" + _NUM + r"\s*(이내|내외)?")
# 표: 농금원 '합계 5 50% 300 …'(모태펀드 출자액), 수은 '출자금액 및 비율 … 합계 1,500'
AMT_SUMROW = re.compile(r"합계\s+\d+\s+\d+%\s+(?P<eok>\d[\d,]*)\s")
AMT_EXIM = re.compile(r"출자금액\s*및\s*비율[\s\S]{0,600}?합계\s+(?P<eok>\d[\d,]*)\s")


def _v(m):
    jo = m.groupdict().get("jo")
    return float(m.group("eok").replace(",", "")) + (float(jo.replace(",", "")) * 10000 if jo else 0)


def find_amount_loose(text):
    for m in AMT_LABELED2.finditer(text):
        if AMT_NOT.search(text[max(0, m.start() - 30):m.end()]) or "%" in m.group(0):
            continue
        if (v := _v(m)) > 0:
            return {"amount": v, "amount_ev": " ".join(m.group(0).split())[:80]}
    funds = {}
    for m in AMT_FUNDLINE.finditer(text):
        if AMT_NOT.search(m.group(0)):
            continue
        funds.setdefault(re.sub(r"\s", "", m.group("name")), (_v(m), m.group(0)))
    if funds:
        v = sum(a for a, _ in funds.values())
        return {"amount": v, "amount_ev": " + ".join(" ".join(e.split())[:40] for _, e in funds.values())[:160]}
    for rx in (AMT_EXIM, AMT_SUMROW, AMT_SUMROW2, AMT_GARBLED):
        if (m := rx.search(text)) and (v := _v(m)) > 0:
            return {"amount": v, "amount_ev": " ".join(m.group(0).split())[-80:]}
    # 농금원 표의 줄 하나짜리 사업: '미래혁신성장 1 55% 110 90 이상 200 이상' → 모태펀드 출자액 110
    if AMT_APFS_HEAD.search(text):
        rows = [m for m in AMT_APFS_ROW.finditer(text)]
        if rows:
            return {"amount": sum(_v(m) for m in rows), "amount_ev": " + ".join(" ".join(m.group(0).split())[:40] for m in rows)[:160]}
    return {}


# 농금원 표: '합계 7 - 656 414 이상 1,070 이상', '합계 4 180 160 이상 340 이상'(개수 다음이 모태펀드 출자액)
AMT_SUMROW2 = re.compile(r"합\s*계\s+\d+\s+(?:-\s+|\d+%\s+)?(?P<eok>\d[\d,]*)\s+[\d,]+\s*이상")
AMT_APFS_HEAD = re.compile(r"모태\s*펀드\s+민간\s*출자\s+결성\s*총액")
AMT_APFS_ROW = re.compile(r"(?m)\s\d+\s+(?:\d+%|-)\s+(?P<eok>\d[\d,]*)\s+[\d,]+\s*이상\s+[\d,]+\s*이상")
# PDF 글자 순서가 뒤섞인 경우: '출자 규모 억원 : 1,163'
AMT_GARBLED = re.compile(r"출자\s*규모\s*억\s*원\s*[:：]\s*(?P<eok>\d[\d,]*)")


def body_events(it):
    """첨부를 읽지 못한 공고는 게시글 본문(body, 공고 상세 HTML에서 이미 모은 글자)에서 일정을 읽는다.

    모태(한국벤처투자)처럼 첨부 다운로드가 robots.txt로 막힌 기관의 유일한 합법 경로다.
    본문에 날짜가 적혀 있을 때만 쓰고(없으면 비워 둠), 근거 문장 앞에 '본문'이라고 밝힌다.
    """
    body = (it.get("body") or "").strip()
    if len(body) < 20:
        return []
    evs = extract_events(body, it["published"])
    for e in evs:
        e["evidence"] = "본문: " + e["evidence"]
    return evs


RANK = {"ok": 3, "no_date": 2, "no_text": 1}
# 실패했거나 아직 협회 게시판에 없는 건은 이 상태로 두고, retry-days가 지나면 다시 본다.
# (매 실행의 제한된 건수가 오래된 미등록 건으로 차지 않게 한다.)
RETRY_STATUS = {"download_failed", "kvca_not_found", "kvca_no_date"}
# 다시 보는 간격(일). None이면 --retry-days를 따른다.
# 협회 게시판은 기관 공고 뒤 늦게(십여 일 뒤) 올라오기도 해서 미등록 건은 조금 느리게 다시 본다.
RETRY_AFTER = {"download_failed": None, "kvca_not_found": 14, "kvca_no_date": 7}


# ── 한국벤처캐피탈협회(KVCA) 출자공고 게시판 ────────────────────────
# 한국벤처투자(kvic.or.kr)는 robots.txt가 첨부 다운로드 경로(/fileDown/)를 막아 공고문을 받을 수 없다.
# 같은 공고가 협회 출자공고 게시판에 LP명 '한국벤처투자'로 올라오고, 목록에 신청기한이, 상세에 첨부문서가
# 있어 그쪽에서 일정을 읽는다(협회 robots.txt는 404 = 제한 없음).
KVCA_LIST = "https://www.kvca.or.kr/Program/invest/list.html?a_cd=8&a_gb=board&a_item=0&sm=2_2_2"
KVCA_DETAIL = "https://www.kvca.or.kr/Program/invest/listbody.html?a_gb=board&a_cd=8&a_item=0&sm=2_2_2&keyfield=&key=&page=1"
KVCA_LP = "한국벤처투자"
KVCA_MAX_PAGES = 8  # 6개월치를 덮을 만큼(한 페이지 10건, 한 달 10건 안팎)
# 협회 서버는 브라우저가 아닌 기본 UA를 403으로 거절한다. 봇임을 밝히되 브라우저 형식으로 보낸다.
KVCA_UA = "Mozilla/5.0 (compatible; venture-news-bot/0.1; +https://github.com/jootaanim/venture-news)"
_KVCA_ROWS = None  # 실행 한 번에 목록은 한 번만 받는다


def kvca_get(url, last_hit):
    """협회 게시판 한 장을 받는다. robots.txt 확인·요청 간격은 다른 기관과 같게 지킨다."""
    rp = robots_for(url)
    if rp is False:
        return None
    if rp and not rp.can_fetch(KVCA_UA, url):
        return None
    host = urlparse(url).netloc
    wait = crawl_delay(rp) - (time.time() - last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    try:
        r = requests.get(url, headers={"User-Agent": KVCA_UA}, timeout=60, verify=CA)
    except requests.RequestException:
        return None
    last_hit[host] = time.time()
    if r.status_code != 200 or "<html" not in r.text[:500].lower():
        return None
    return r.text


def _cells(row_html):
    return [" ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", c)).split())
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row_html, re.S)]


def kvca_parse(html_text):
    """목록 표의 한 줄에서 공고 정보를 뽑는다: LP명·공고명·공고일·신청기한·상세주소."""
    rows = []
    html_text = re.sub(r"<!--.*?-->", "", html_text, flags=re.S)  # 주석 처리된 옛 값은 읽지 않는다
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, re.S):
        cells = _cells(row)
        if len(cells) < 6:
            continue
        po = re.search(r"po_no=(\d+)", row)
        notice = re.search(r"20\d\d-\d\d-\d\d", cells[3])
        due = re.search(r"20\d\d-\d\d-\d\d", cells[4])
        if not po or not notice:
            continue
        rows.append({"no": int(po.group(1)), "lp": cells[1], "title": cells[2],
                     "notice": notice.group(0), "due": due.group(0) if due else "",
                     "url": f"{KVCA_DETAIL}&po_no={po.group(1)}"})
    return rows


def kvca_rows(last_hit, since):
    """LP명이 '한국벤처투자'인 협회 출자공고를 최근 순으로, since보다 앞선 공고일이 나오면 그만 읽는다."""
    global _KVCA_ROWS
    if _KVCA_ROWS is not None:
        return _KVCA_ROWS
    rows = []
    for page in range(1, KVCA_MAX_PAGES + 1):
        got = kvca_get(f"{KVCA_LIST}&page={page}", last_hit)
        page_rows = kvca_parse(got) if got else []
        if not page_rows:
            break
        rows += [r for r in page_rows if r["lp"] == KVCA_LP]
        if max(r["notice"] for r in page_rows) < since:  # 한 장이 통째로 6개월 전보다 앞서면 충분히 왔다
            break
    _KVCA_ROWS = rows
    return rows


def _norm_title(s):
    """제목 비교용: [기관] 머리말·공백·문장부호를 걷어 낸다."""
    s = re.sub(r"\[[^\]]{1,30}\]", " ", s)
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", s).lower()


def kvca_match(it, rows):
    """기관 공고와 같은 협회 공고를 제목·공고일로 찾는다. 없으면 None."""
    pub = datetime.strptime(it["published"], "%Y-%m-%d").date()
    want = _norm_title(it["title"])
    best, best_score = None, (0, 0)
    for r in rows:
        diff = abs((datetime.strptime(r["notice"], "%Y-%m-%d").date() - pub).days)
        if diff > 10:  # 공고일이 열흘 넘게 벌어지면 다른 공고다
            continue
        have = _norm_title(r["title"])
        if have == want:
            level = 3
        elif min(len(want), len(have)) >= 10 and (want in have or have in want):
            level = 2
        elif difflib.SequenceMatcher(None, want, have).ratio() >= 0.85:
            level = 1
        else:
            continue
        if (level, -diff) > best_score:
            best, best_score = r, (level, -diff)
    return best


def _cell_after(html_text, label):
    m = re.search(r"<th[^>]*>\s*" + label + r"\s*</th>\s*<td[^>]*>(.*?)</td>", html_text, re.S)
    return " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else ""


def kvca_detail(row, last_hit):
    """협회 상세 화면에서 신청기한과 첨부문서(공고문) 주소를 읽는다."""
    out = {"url": row["url"], "due": row.get("due", ""), "attachments": []}
    html_text = kvca_get(row["url"], last_hit)
    if not html_text:
        return out
    due = re.search(r"20\d\d-\d\d-\d\d", _cell_after(html_text, "신청기한"))
    if due:
        out["due"] = due.group(0)
    for href, name in re.findall(r"<a href='(/files/download\.html\?[^']*)'[^>]*>(.*?)</a>", html_text, re.S):
        name = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", name)).split()).replace("+", " ")
        if name.lower().endswith(DOC_EXT) and not SKIP_NAME.search(name):
            out["attachments"].append({"name": name,
                                       "url": "https://www.kvca.or.kr" + html_lib.unescape(href)})
    return out


def kvca_read(it, key, last_hit, since):
    """한국벤처투자 출자계획 공고를 협회 게시판에서 찾아, 첨부 공고문의 일정(또는 목록의 신청기한)을 기록한다."""
    rec = {"source": it["source"], "title": it["title"], "url": it["url"], "published": it["published"],
           "status": "kvca_not_found", "events": [], "tried": str(date.today())}
    row = kvca_match(it, kvca_rows(last_hit, since))
    if not row:
        rec["note"] = "한국벤처캐피탈협회(KVCA) 출자공고에서 같은 공고를 찾지 못함"
        return rec
    det = kvca_detail(row, last_hit)
    rec["kvca"] = {"no": row["no"], "url": det["url"], "title": row["title"], "due": det["due"]}
    src = dict(it, url=det["url"])  # 첨부를 내려받을 때의 Referer는 협회 상세 화면
    best = None
    for n, att in enumerate(det["attachments"][:3]):
        r = read_one(f"{key}__kvca{n}", src, att, last_hit)
        if best is None or RANK.get(r["status"], 0) > RANK.get(best["status"], 0):
            best = r
        if r["status"] == "ok":
            break
    if best:
        rec.update({k: best[k] for k in ("status", "events", "file", "pages", "amount", "amount_ev", "amount_each") if best.get(k) is not None})
        if best.get("note"):
            rec["note"] = "KVCA 붙임: " + best["note"]
    due = det["due"] or row.get("due")
    # 첨부에서 접수마감을 못 읽었더라도 협회 목록·상세의 신청기한이 있으면 그것을 쓴다.
    if rec["events"] and not any(e["type"] == "접수마감" for e in rec["events"]) and due:
        rec["events"] = [e for e in rec["events"] if e["date"] > due]
        rec["events"].insert(0, {"type": "접수마감", "date": due, "evidence": "한국벤처캐피탈협회(KVCA) 출자공고 신청기한"})
    elif not rec["events"] and due:
        rec["events"] = [{"type": "접수마감", "date": due,
                          "evidence": "한국벤처캐피탈협회(KVCA) 출자공고 신청기한"}]
    if rec["events"]:
        rec["status"] = "ok"
    else:
        rec["status"] = "kvca_no_date"
        rec["note"] = " / ".join(n for n in (rec.get("note", ""), "첨부·신청기한에서 접수마감을 찾지 못함") if n)
    return rec


def notices_in(f):
    """data/<기관>.json의 공고 목록. results_gp.json처럼 사전({기관-번호: …})인 파일은 건너뛴다."""
    data = json.loads(f.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def body_amounts(records):
    """첨부에서 금액을 못 읽은 출자계획은 게시글 본문(예: 군인공제회 '총 3,000억원 내외')에서 읽는다."""
    n = 0
    for f in sorted((ROOT / "data").glob("*.json")):
        if f.name == "events.json":
            continue
        for it in notices_in(f):
            if it.get("kind") != "notice" or it.get("category") != "출자계획" or not it.get("body"):
                continue
            key = f'{it["source"]}-{it["id"]}'
            rec = records.get(key)
            if rec and rec.get("amount"):
                continue
            if a := find_amount(it["body"]):
                a["amount_ev"] = "본문: " + a["amount_ev"]
                if rec is None:
                    rec = records[key] = {"source": it["source"], "title": it["title"], "url": it["url"],
                                          "published": it["published"], "status": "no_pdf", "events": [], "tried": str(date.today())}
                rec.update(a)
                n += 1
    return n


def load():
    return json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}


def save(records):
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")


def read_one(cache_key, it, att, last_hit):
    """첨부파일 하나를 받아(또는 캐시에서) 일정을 뽑은 기록을 돌려준다."""
    # 다시 읽을 때 같은 파일을 또 받지 않도록 글자만 로컬에 캐시한다(.cache는 저장소에 올리지 않는다).
    cfile = CACHE / (re.sub(r"[^0-9A-Za-z가-힣_-]", "_", cache_key) + ".txt")
    cached = cfile.read_text(encoding="utf-8") if cfile.exists() else None
    if cached is not None:
        data, status, note = b"cached", "ok", ""
    else:
        data, status, note = fetch_pdf(it, att, last_hit)
    rec = {"source": it["source"], "title": it["title"], "url": it["url"], "published": it["published"],
           "file": att["name"], "status": status, "note": note, "events": [], "tried": str(date.today())}
    if data:
        try:
            if cached is not None:
                text, pages = cached, None
            else:
                text, pages = doc_text(data)
                CACHE.mkdir(parents=True, exist_ok=True)
                cfile.write_text(text, encoding="utf-8")
            rec["pages"] = pages
            if len(text.strip()) < 50:
                rec["status"], rec["note"] = "no_text", "텍스트가 없는 문서(스캔본 가능성)"
            else:
                rec["events"] = extract_events(text, it["published"])
                rec.update(find_amount(text))
                rec["status"] = "ok" if rec["events"] else "no_date"
        except Exception as e:
            rec["status"], rec["note"] = "parse_failed", type(e).__name__
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=str(date.today() - timedelta(days=183)))
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--retry-days", type=int, default=3, help="다운로드 실패 건을 다시 시도하기까지의 일수")
    ap.add_argument("--redo", action="store_true", help="이미 처리한 공고도 다시 처리")
    ap.add_argument("--redo-status", default="", help="이 상태(쉼표로 여러 개)로 기록된 공고만 다시 처리. 예: no_date,parse_failed")
    ap.add_argument("--skip-source", default="", help="이번에 건너뛸 기관(쉼표로 여러 개)")
    ap.add_argument("--only-source", default="", help="이번에 처리할 기관만(쉼표로 여러 개)")
    ap.add_argument("--amount-from-cache", action="store_true", help="내려받지 않고 캐시된 글자에서 출자금액만 다시 읽는다")
    args = ap.parse_args()

    records = load()
    if args.amount_from_cache:
        n = 0
        for key, rec in records.items():
            files = [f for k in (key, f"{key}__1", f"{key}__2")
                     if (f := CACHE / (re.sub(r"[^0-9A-Za-z가-힣_-]", "_", k) + ".txt")).exists()]
            if not files:
                continue  # 캐시가 없는 곳(다른 PC·CI에서 읽은 공고)은 기존 금액을 그대로 둔다
            rec.pop("amount", None), rec.pop("amount_ev", None), rec.pop("amount_each", None)
            for cfile in files:
                if a := find_amount(cfile.read_text(encoding="utf-8")):
                    rec.update(a)
                    n += 1
                    break
        n += body_amounts(records)
        save(records)
        print(f"출자금액을 읽은 공고 {n}건")
        return
    todo = []
    for f in sorted((ROOT / "data").glob("*.json")):
        if f.name == "events.json":
            continue
        for it in notices_in(f):
            if it.get("kind") != "notice" or it["category"] not in TARGET_CATEGORIES or it["published"] < args.since:
                continue
            key = f'{it["source"]}-{it["id"]}'
            old = records.get(key)
            only = set(filter(None, args.only_source.split(",")))
            if only and it["source"] not in only:
                continue
            if it["source"] in set(filter(None, args.skip_source.split(","))):
                continue
            redo_this = args.redo or (old and old["status"] in set(filter(None, args.redo_status.split(","))))
            # 협회(KVCA) 연동 전에 남은 한국벤처투자 skipped 기록은 이번에 한 번 다시 처리한다.
            recheck = bool(old) and old["status"] == "skipped" and it["source"] == KVCA_LP
            if old and not redo_this and not recheck:
                if old["status"] not in RETRY_STATUS:
                    continue
                # 실패했거나 협회에 아직 없는 건은 정해진 간격이 지난 뒤 다시 본다(매 실행마다 슬롯을 쓰지 않게).
                days = RETRY_AFTER.get(old["status"]) or args.retry_days
                if old.get("tried", "") > str(date.today() - timedelta(days=days)):
                    continue
            kvca_plan = it["source"] == KVCA_LP and it["category"] == "출자계획"
            pdfs = [a for a in it.get("attachments", []) if a.get("url") and bare_name(a["name"]).lower().endswith(DOC_EXT) and not SKIP_NAME.search(a["name"])]
            if not pdfs and not kvca_plan:
                rec = {"source": it["source"], "title": it["title"], "url": it["url"], "published": it["published"],
                       "status": "no_pdf", "events": [], "tried": str(date.today())}
                if evs := body_events(it):  # 첨부가 없어도 본문에 일정이 적혀 있으면 쓴다
                    rec.update({"status": "ok", "events": evs, "note": "본문에서 읽음"})
                records[key] = rec
                continue
            # 공고문 이름이 들어간 파일을 먼저, 같은 조건이면 PDF를 한글 파일보다 먼저 쓴다.
            pdfs.sort(key=lambda a: (0 if re.search(r"공고|계획", a["name"]) else 1, 0 if bare_name(a["name"]).lower().endswith(".pdf") else 1))
            todo.append((key, it, pdfs[:3]))  # 첫 파일에 날짜가 없으면 다음 파일(최대 3개)도 읽는다

    todo.sort(key=lambda t: t[1]["published"], reverse=True)
    todo = todo[: args.limit]
    print(f"대상 {len(todo)}건")
    last_hit = {}
    for key, it, atts in todo:
        rec = None
        if it["source"] == KVCA_LP and it["category"] == "출자계획":
            rec = kvca_read(it, key, last_hit, args.since)
        for n, att in enumerate(atts if rec is None else []):
            r = read_one(key if n == 0 else f"{key}__{n}", it, att, last_hit)
            # 날짜를 찾은 파일, 아니면 가장 진척된 결과를 남긴다(ok > no_date > 그 외)
            if rec is None or RANK.get(r["status"], 0) > RANK.get(rec["status"], 0):
                rec = r
            if r["status"] == "ok":
                break
        # 첨부를 읽지 못했거나(모태: robots.txt가 막음·서버 거절) 날짜가 없으면 게시글 본문에서 읽는다.
        if rec["status"] != "ok":
            if evs := body_events(it):
                rec.update({"status": "ok", "events": evs,
                            "note": " / ".join(n for n in (rec.get("note", ""), "본문에서 읽음") if n)})
        records[key] = rec
        print(f"[{rec['status']}] {it['source']} {it['published']} {it['title'][:36]} -> {[(e['type'], e['date']) for e in rec['events']]} {rec.get('note', '')}")
        save(records)
    body_amounts(records)
    save(records)
    print(f"완료: 전체 {len(records)}건 기록 -> {OUT}")


if __name__ == "__main__":
    main()
