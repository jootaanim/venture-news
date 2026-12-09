"""data/kvic.json + site/template.html -> site/index.html (데이터가 안에 들어간 단일 파일).

데이터를 HTML 안에 넣어서, 파일을 더블클릭해 열거나 패널 미리보기로 열어도 데이터가 보인다.
"""
import json
from datetime import datetime, timedelta, timezone
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 기관마다 카테고리 이름이 달라서 화면용 공통 카테고리로 맞춘다.
MAIN = {"출자계획", "선정결과", "접수현황", "서류결과", "질의응답"}
ALIAS = {"선정공고": "출자계획"}  # 한국성장금융 '선정공고' = 위탁운용사 선정계획 공고


NEWS_CATS = {"VC·펀드", "출자·LP", "벤처기업"}
PRIORITY_OUTLETS = {"더벨", "딜사이트"}
OUTLET_ALIAS = {"thebell Free": "더벨", "THE BELL": "더벨"}


# 기관이 붙인 분류와 제목이 어긋나는 경우(예: 한국성장금융은 "서류심사 결과" 글에도 【선정결과】를 붙인다)는
# 제목을 우선한다. 제목에 "서류심사 결과"가 있으면 최종 선정이나 출자계획이 아니라 서류결과다.
DOC_RESULT = re.compile(r"서류\s*심사\s*(결과|발표)|서류\s*결과")
TITLE_RULES = [
    (DOC_RESULT, "서류결과"),
    (re.compile(r"접수\s*(현황|결과)"), "접수현황"),
    (re.compile(r"질의\s*응답"), "질의응답"),
]


def norm_cat(cat, title=""):
    cat = ALIAS.get(cat, cat)
    # 기관이 넓은 분류(출자계획·선정결과·기타)로 올렸더라도 제목에 분명한 표현이 있으면 그 종류로 본다.
    if cat in ("출자계획", "선정결과", "기타"):
        for rx, to in TITLE_RULES:
            if rx.search(title):
                return to
    return cat if cat in MAIN or cat in NEWS_CATS else "기타"


items = []
for f in sorted((ROOT / "data").glob("*.json")):
    if f.name in ("events.json", "results_gp.json"):  # 공고문에서 뽑은 일정·운용사 색인은 따로 읽는다
        continue
    items += json.loads(f.read_text(encoding="utf-8"))

# 연기금·공제회·우정사업본부 게시판에는 해외주식, 부동산, PEF 등 벤처캐피탈과 무관한 공고도 섞여 있어
# 국내 VC 대상 공고만 남긴다. (제목에 VC·벤처가 있고, 제외 키워드가 없는 글)
MIXED_BOARDS = {"우정사업본부", "군인공제회", "교직원공제회", "국민연금", "과학기술인공제회"}
KEEP = re.compile(r"VC|벤처")
DROP = re.compile(r"해외|주식|채권|부동산|헤지|인프라")


# 뉴스는 키워드 검색 결과라 무관한 기사가 섞인다. 제목에 투자·벤처 관련 단어가 있는 기사만 남긴다.
NEWS_KEEP = re.compile(
    r"벤처|VC|펀드|투자|스타트업|창업|출자|IPO|상장|시리즈|유치|LP|GP|운용사|캐피탈|캐피털|모태|성장금융|인수|M&A|엑시트|딥테크|세컨더리",
    re.I,
)


def relevant(it):
    if it.get("kind") == "article":
        return bool(NEWS_KEEP.search(it["title"]))
    if it["source"] not in MIXED_BOARDS:
        return True
    return bool(KEEP.search(it["title"])) and not DROP.search(it["title"])


items = [it for it in items if relevant(it)]

# 우정사업본부처럼 같은 공고를 날짜만 바꿔 다시 올리는 게시판은 가장 최근 것 하나만 둔다.
# (한국벤처투자·한국성장금융 등은 같은 제목의 별개 공지가 있을 수 있어 그대로 둔다.)
seen, deduped = set(), []
for it in sorted(items, key=lambda x: x["published"], reverse=True):
    key = (it["source"], " ".join(it["title"].split()))
    if it["source"] in MIXED_BOARDS and key in seen:
        continue
    seen.add(key)
    deduped.append(it)
items = deduped

# 다른 기관이 대신 공고하는 출자사업을 실제 출자자 버튼에도 보이게 하는 규칙(예: ("기업은행", re.compile(r"IBK"))).
# 지금은 비워 둔다: '기은' 버튼은 기업은행이 직접 올린 공고(collect_ibk.py)만 보여 준다(운영자 요청, 2026-11-27).
FUNDER_RULES = []


def funders(it):
    if it.get("kind", "notice") != "notice":
        return []
    return [name for name, rx in FUNDER_RULES if name != it["source"] and rx.search(it["title"])]


from kdb_url import detail_url  # 산업은행은 글 상세 주소를 계산해서 쓴다(scripts/kdb_url.py)


def pick_url(it):
    if it["source"] == "산업은행":
        return detail_url(it["id"])
    return it["url"]


slim = [
    {
        "id": f'{it["source"]}-{it["id"]}',
        "src": it["source"],
        "kind": it.get("kind", "notice"),
        "pub": OUTLET_ALIAS.get(it.get("outlet", ""), it.get("outlet", "")),
        "pri": 1 if OUTLET_ALIAS.get(it.get("outlet", ""), it.get("outlet", "")) in PRIORITY_OUTLETS else 0,
        "cat": norm_cat(it["category"], it["title"]),
        "title": " ".join(it["title"].split()),
        "date": it["published"],
        "url": pick_url(it),
        "files": len(it.get("attachments", [])),
        "also": funders(it),
    }
    for it in items
]
# 최신순, 같은 날짜 안에서는 최우선 매체(더벨·딜사이트) 기사를 먼저 둔다.
slim.sort(key=lambda x: (x["date"], x["pri"], x["id"]), reverse=True)

tpl = (ROOT / "site" / "template.html").read_text(encoding="utf-8")
tag = '<script src="data.js"></script>'
assert tag in tpl, "template.html에 data.js 자리표시가 없습니다"
# </ 가 들어간 제목이 script를 끊지 않도록 이스케이프
payload = json.dumps(slim, ensure_ascii=False).replace("</", "<\\/")

# 공고문 PDF에서 추출한 일정. 사이트에 올라가는 공고(필터 통과)에 속한 일정만 쓴다.
EVENT_TYPES = {"접수마감", "서류심사", "PT심사", "선정발표"}
link_of = {f'{it["source"]}-{it["id"]}': pick_url(it) for it in items if it.get("kind") == "notice"}
kept = {f'{it["source"]}-{it["id"]}' for it in items if it.get("kind") == "notice"}
events = []
ev_file = ROOT / "data" / "events.json"
ALL_RECS = json.loads(ev_file.read_text(encoding="utf-8")) if ev_file.exists() else {}
# 첨부를 자동으로 읽을 수 없는 기관(모태 등)의 일정을 운영자가 직접 적은 파일.
# 형식: {"한국벤처투자-5235": [{"type": "접수마감", "date": "2026-12-10"}], ...}  (키 = 기관-게시글번호)
_man = ROOT / "data" / "manual" / "events.json"
_by_key = {f'{it["source"]}-{it["id"]}': it for it in items if it.get("kind") == "notice"}
for key, evs in (json.loads(_man.read_text(encoding="utf-8")) if _man.exists() else {}).items():
    it = _by_key.get(key)
    if not it:
        continue
    rec = ALL_RECS.setdefault(key, {"source": it["source"], "title": it["title"], "url": it["url"], "events": []})
    rec["status"] = "ok"
    rec["events"] = [e for e in rec.get("events", []) if e["type"] not in {m["type"] for m in evs}] + [
        {"type": m["type"], "date": m["date"], "evidence": m.get("evidence", "운영자 직접 입력")} for m in evs]
if True:
    for key, rec in ALL_RECS.items():
        if key not in kept or rec.get("status") != "ok":
            continue
        # 이미 저장된 추출 결과에도 같은 검증을 적용한다: 심사·발표는 접수마감보다 뒤여야 한다.
        due = next((e["date"] for e in rec["events"] if e["type"] == "접수마감"), None)
        for e in rec["events"]:
            if due and e["type"] != "접수마감" and e["date"] <= due:
                continue
            if e["type"] in EVENT_TYPES:
                events.append({
                    "d": e["date"], "t": e["type"], "src": rec["source"],
                    "title": " ".join(rec["title"].split()), "url": link_of.get(key, rec["url"]),
                    "also": [n for n, rx in FUNDER_RULES if rx.search(rec["title"])],
                    "ev": " ".join(e["evidence"].split()), "file": rec.get("file", ""),
                })
events.sort(key=lambda x: (x["d"], x["t"]))
ev_payload = json.dumps(events, ensure_ascii=False).replace("</", "<\\/")

# ── 상단 숫자 카드용 통계 ──────────────────────────────────────────────
# 같은 출자사업을 여러 기관이 함께 공고하거나(예: 국민성장펀드를 산은·성장금융·신한자산이 각각 게시)
# 재공고·변경공고가 따로 올라오므로, 제목의 핵심 낱말이 겹치는 공고는 하나의 사업으로 본다.
_STOP = set("출자사업 출자 사업 위탁운용사 운용사 선정 선정계획 계획 공고 결과 선정결과 최종 최종선정 정시 수시 모집 공모 "
            "위탁 운용 기관 건 관련 안내 재공고 재 변경 변경공고 선정공고 펀드 출자계획 게시 게시의 국내 해외 블라인드 VC PE VC펀드 투자".split())


def _toks(t):
    t = re.sub(r"[「」『』\[\]()（）·,.\-–~/:]", " ", t)
    out = set()
    for w in t.split():
        w = re.sub(r"(의|을|를|에|및)$", "", w)
        if w and w not in _STOP and not re.fullmatch(r"\d{1,2}", w):
            out.add(w)
    return out


def _same(a, b, th=0.6):
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= th


TODAY = datetime.now(timezone(timedelta(hours=9))).date()
YEAR = TODAY.year
ev_recs = ALL_RECS  # 자동 추출 + 운영자 입력(data/manual/events.json)
notices = [it for it in slim if it["kind"] == "notice"]
plans = [it for it in notices if it["cat"] == "출자계획"]
results = [it for it in notices if it["cat"] == "선정결과"]


def _due(it):
    rec = ev_recs.get(it["id"]) or {}
    return next((e["date"] for e in rec.get("events", []) if e["type"] == "접수마감"), None)


# 진행 중인 출자사업: 최근 3개월 안에 출자계획을 공고했고, 그 뒤 같은 사업의 최종 선정결과 공고가 없으며,
# 접수마감일(첨부에서 찾은 경우)로부터 3개월이 지나지 않은 사업. 같은 사업은 한 번만 센다.
cut12 = str(TODAY - timedelta(days=91))  # 공고일로부터 3개월이 지나면 제외
cut_due = str(TODAY - timedelta(days=91))
ongoing = []
for p in sorted(plans, key=lambda x: x["date"], reverse=True):
    if p["date"] < cut12:
        continue
    tp = _toks(p["title"])
    if any(r["date"] >= p["date"] and _same(tp, _toks(r["title"])) for r in results):
        continue
    due = _due(p)
    if due and due < cut_due:
        continue
    if any(_same(tp, _toks(o["title"])) for o in ongoing):
        continue
    ongoing.append(p)


# 출자기관 수: 그 해에 출자계획 공고를 한 번 이상 올린 기관(중복 제거)
def _orgs(y):
    return sorted({it["src"] for it in plans if it["date"].startswith(str(y))})


# 총 출자금액: 출자계획 공고문(첨부)에서 '총 …억원'을 읽은 공고만 더한다. 재공고·변경공고는 원래 공고와
# 같은 사업이라 빼고, 기관이 달라도 금액이 같고 제목이 겹치면 한 번만 센다.
# 여러 기관이 함께 공고한 사업은 주관기관 몫으로 센다. 공고만으로는 주관기관을 알 수 없어
# 공고문에 '주관기관별 각 N억원'이 있으면 공고한 주관기관마다 N억씩 나누고, 그 밖에는
# 정책 모펀드 운용기관 우선순위로 정한다(앞일수록 주관): 산업은행 > 한국벤처투자 > 한국성장금융 > 수출입은행 > 기업은행 > 그 외.
LEAD_ORDER = ["산업은행", "한국벤처투자", "한국성장금융", "수출입은행", "기업은행"]


# 사업 이름에 기관 이름이 들어 있으면(예: 「2025 IBK 혁신펀드」) 그 기관이 함께 공고했을 때 그 기관을 주관으로 본다.
OWN_NAME = {"기업은행": re.compile(r"IBK"), "산업은행": re.compile(r"KDB"), "수출입은행": re.compile(r"수출입은행|수은")}


# 공동 주관기관이 공고를 모두 올리지 않는 사업의 주관기관 목록(운영자 확인). '주관기관별 각 N억원' 나누기에 쓴다.
KNOWN_CO_LEADS = [
    (re.compile(r"글로벌\s*스케일업\s*협력\s*펀드"), ["산업은행", "기업은행", "수출입은행"]),  # 2026-12-04 운영자 확인
]


def _rank(src, title=""):
    if src in OWN_NAME and OWN_NAME[src].search(title):
        return -1
    return LEAD_ORDER.index(src) if src in LEAD_ORDER else len(LEAD_ORDER)


_kv = ROOT / "data" / "kvic.json"
KVIC_RAW = json.loads(_kv.read_text(encoding="utf-8")) if _kv.exists() else []
KVIC_AMT = re.compile(r"(?m)^[ \t]*-?[ \t]*(출자\s*요청\s*액|모태\s*출자\s*액|모펀드\s*출자\s*액)\s*[:：]\s*"
                      r"(?:(?P<jo>\d[\d,]*(?:\.\d+)?)\s*조\s*)?(?P<eok>\d[\d,]*(?:\.\d+)?)\s*억\s*원")


def _amount(y):
    seen = []  # [금액, 낱말, 공고]
    for it in sorted(plans, key=lambda x: x["date"]):
        if not it["date"].startswith(str(y)) or re.search(r"재\)?\s*공고|변경", it["title"]):
            continue
        a = (ev_recs.get(it["id"]) or {}).get("amount")
        if not a:
            continue
        tk = _toks(it["title"])
        dup = next((g for g in seen if a == g[0] and _same(tk, g[1], 0.5)), None)
        if dup:
            dup[3].append(it)
            if _rank(it["src"], it["title"]) < _rank(dup[2]["src"], dup[2]["title"]):
                dup[2] = it  # 주관기관 공고로 바꿔 단다
            continue
        seen.append([a, tk, it, [it]])
    by = {}
    for a, _, it, members in seen:
        each = max((ev_recs.get(m["id"]) or {}).get("amount_each") or 0 for m in members)
        if each:
            # 공고문에 '주관기관별 각 N억원'이 있으면 공고한 주관기관마다 N억씩, 남는 몫은 '주관기관 미확인'
            srcs = {m["src"] for m in members}
            for rx, leads in KNOWN_CO_LEADS:  # 공고를 올리지 않았거나 수집하지 않는 공동 주관기관
                if rx.search(it["title"]):
                    srcs |= set(leads)
            srcs = sorted(srcs, key=_rank)
            for sname in srcs:
                by[sname] = by.get(sname, 0) + each
            rest = a - each * len(srcs)
            if rest > 0:
                by["주관기관 미확인"] = by.get("주관기관 미확인", 0) + rest
            continue
        by[it["src"]] = by.get(it["src"], 0) + a
    # 한국벤처투자(모태)는 첨부 공고문을 robots.txt가 막아 출자계획 금액을 읽을 수 없다.
    # 대신 게시글 본문의 '선정 결과'에 적힌 모태 출자액(출자요청액·모태출자액·모펀드 출자액)을 더한다.
    # 연도는 제목의 사업연도('2025년 12월 수시'), 없으면 게시일 연도. 지역성장펀드 '결성예정액'은 출자액이 아니라 뺀다.
    kv, kn = 0.0, 0
    for it in KVIC_RAW:
        if it.get("category") != "선정결과" or re.search(r"재\)?\s*공고|변경|정정", it["title"]):
            continue
        ty = re.search(r"(20\d\d)\s*년", it["title"])
        if (ty.group(1) if ty else it["published"][:4]) != str(y):
            continue
        vals = [float(m.group("eok").replace(",", "")) + (float(m.group("jo").replace(",", "")) * 10000 if m.group("jo") else 0)
                for m in KVIC_AMT.finditer(it.get("body") or "")]
        if vals:
            kv += sum(vals)
            kn += 1
    if kv:
        by["한국벤처투자"] = by.get("한국벤처투자", 0) + kv
    return {"eok": sum(g[0] for g in seen) + kv, "n": len(seen) + kn, "kvic_n": kn,
            "by": sorted(by.items(), key=lambda x: -x[1])}


stats = {
    "today": str(TODAY),
    "ongoing": [{"src": o["src"], "title": o["title"], "date": o["date"], "url": o["url"], "due": _due(o)} for o in ongoing],
    "orgs": {"y": YEAR, "now": _orgs(YEAR), "prev": _orgs(YEAR - 1),
             # 기관별 출자계획 공고 수(목록 표시용)
             "cnt": {str(y): {s: sum(1 for it in plans if it["src"] == s and it["date"].startswith(str(y))) for s in _orgs(y)}
                     for y in (YEAR, YEAR - 1)}},
    "amount": {"y": YEAR, "now": _amount(YEAR), "prev": _amount(YEAR - 1)},
}
stats_payload = json.dumps(stats, ensure_ascii=False).replace("</", "<\\/")

# 사이트를 만든 시각(한국 시간). 서버(GitHub)는 UTC라서 시간대를 명시한다.
KST = timezone(timedelta(hours=9))
built = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
html = tpl.replace(tag, f'<script>window.DATA={payload};window.EVENTS={ev_payload};window.STATS={stats_payload};window.BUILT="{built}";</script>')

# 운용사 검색 색인(검색할 때만 내려받는 별도 파일): 최종 선정결과 공고와 거기서 읽은 이름 줄
_gp_file = ROOT / "data" / "results_gp.json"
_gp = json.loads(_gp_file.read_text(encoding="utf-8")) if _gp_file.exists() else {}
_NOT_FINAL = re.compile(r"서류|접수\s*(현황|결과)|계획|질의|설명회|\d차\s*심사")
gp_rows = []
for it in items:
    key = f'{it["source"]}-{it["id"]}'
    rec = _gp.get(key)
    if it.get("kind") != "notice" or not rec or not rec.get("lines") or _NOT_FINAL.search(it["title"]):
        continue
    gp_rows.append({"s": it["source"], "d": it["published"], "t": " ".join(it["title"].split()), "u": pick_url(it), "l": rec["lines"]})
gp_rows.sort(key=lambda r: r["d"], reverse=True)
# 모태(한국벤처투자)는 선정결과 첨부를 받을 수 없어, 모태가 공공데이터포털에 공개한
# '한국벤처투자_모태펀드 자조합 운용사정보'(이용허락 제한 없음, data/manual/kvic_gp_opendata.csv)로 운용사별 자조합 수·규모를 보여 준다.
import csv  # noqa: E402
kv_gp = {}
_kv_csv = ROOT / "data" / "manual" / "kvic_gp_opendata.csv"
if _kv_csv.exists():
    with _kv_csv.open(encoding="utf-8-sig") as fh:
        for r in list(csv.reader(fh))[1:]:
            if len(r) >= 4 and r[1].strip():
                a = kv_gp.setdefault(r[1].strip(), [0, 0.0])
                a[0] += 1
                a[1] += float(re.sub(r"[^\d.]", "", r[3]) or 0) / 100  # 백만원 -> 억원
gp_out = {"r": gp_rows, "k": [[n, c, round(e)] for n, (c, e) in sorted(kv_gp.items())],
          "kd": (json.loads(_m.read_text(encoding="utf-8")).get("asof", "") if (_m := ROOT / "data" / "manual" / "kvic_gp_opendata.json").exists() else "")}  # 공공데이터 판의 기준일
(ROOT / "site" / "gp.json").write_text(json.dumps(gp_out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

out = ROOT / "site" / "index.html"
out.write_text(html, encoding="utf-8")
print(f"{len(slim)}건, 일정 {len(events)}건 -> {out}")
