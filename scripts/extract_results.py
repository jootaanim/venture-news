"""운용사 검색용 색인: 선정결과 공고(게시글 본문 + 첨부파일)에서 운용사 이름이 적힌 줄을 모은다.

- 대상: 분류가 '선정결과'이거나 제목에 '선정 결과'·'최종 선정'이 있는 공고
- 글자: 게시글 본문, 그리고 문서 첨부파일(PDF·한글·워드, 최대 3개). 첨부는 extract_dates.py와 같은 규칙으로 받는다
  (robots.txt·Crawl-delay 준수, 모태 등 SKIP_HOSTS는 받지 않음). 받은 글자는 .cache/result_text에만 둔다.
- 저장: data/results_gp.json  {"기관-번호": {"lines": [...], "status": "...", "tried": "YYYY-MM-DD"}}
  문서 전체가 아니라 이름이 들어갈 만한 짧은 줄(공백 제거, 2~60자)만 남긴다. 사이트 검색은 이 줄들에서 부분 일치로 찾는다.
"""
import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_dates import (DOC_EXT, PERMITTED_HOSTS, SKIP_HOSTS, SKIP_NAME, UA, CA, bare_name,  # noqa: E402
                           crawl_delay, doc_text, fetch_pdf, robots_for)
import time  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

import requests  # noqa: E402
from bs4 import BeautifulSoup  # noqa: E402


def page_text(it, last_hit):
    """수집 단계에서 본문을 저장하지 않은 기관(기업은행 등): 공지 상세 페이지 글자를 읽는다(robots.txt·요청 간격 준수)."""
    url = it["url"]
    host = urlparse(url).netloc
    if host in SKIP_HOSTS:
        return ""
    rp = None if host in PERMITTED_HOSTS else robots_for(url)
    if rp is False or (rp and not rp.can_fetch(UA, url)):
        return ""
    gap = PERMITTED_HOSTS.get(host) or crawl_delay(rp)
    wait = gap - (time.time() - last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=60, verify=CA)
        last_hit[host] = time.time()
        soup = BeautifulSoup(r.content, "html.parser")
        for t in soup(["script", "style", "nav", "header", "footer"]):
            t.decompose()
        return soup.get_text("\n")
    except requests.RequestException:
        return ""

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "results_gp.json"
CACHE = ROOT / ".cache" / "result_text"
IS_RESULT = re.compile(r"선정\s*결과|최종\s*선정")
NOT_RESULT = re.compile(r"서류|접수\s*(현황|결과)|계획|질의|설명회|\d차\s*심사")
# 이름이 아닌 것이 분명한 줄(숫자·날짜·문장 부호만 있거나 안내 문장)
JUNK = re.compile(r"^[\d\s.,%()\-~:·/]+$|합니다|바랍니다|입니다|하였|있습니다|문의|전화|붙임|※")


def lines_of(text):
    out, seen = [], set()
    for ln in re.split(r"[\n\r]+", text):
        ln = re.sub(r"^[\s\-•·ㅇ○◦▪□■▶►*]+", "", ln).strip()
        k = re.sub(r"\s+", "", ln)
        if not 2 <= len(k) <= 60 or JUNK.search(ln) or k in seen:
            continue
        seen.add(k)
        out.append(k)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=15, help="이번에 첨부를 새로 받을 공고 수")
    ap.add_argument("--retry-days", type=int, default=3)
    args = ap.parse_args()

    recs = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = []
    for f in sorted((ROOT / "data").glob("*.json")):
        if f.name in ("events.json", "results_gp.json", "news.json"):
            continue
        for it in json.loads(f.read_text(encoding="utf-8")):
            if it.get("kind") != "notice":
                continue
            if not (it.get("category") == "선정결과" or IS_RESULT.search(it["title"])) or NOT_RESULT.search(it["title"]):
                continue
            key = f'{it["source"]}-{it["id"]}'
            old = recs.get(key)
            need_page = not it.get("body") and not (old or {}).get("page")
            if old and not need_page and (old["status"] == "ok" or old.get("tried", "") > str(date.today() - timedelta(days=args.retry_days))):
                continue
            todo.append((key, it))
    todo.sort(key=lambda t: t[1]["published"], reverse=True)
    print(f"대상 {len(todo)}건")
    last_hit, fetched = {}, 0
    CACHE.mkdir(parents=True, exist_ok=True)
    for key, it in todo:
        texts, status, notes = [it.get("body") or ""], "ok", []
        page_done = False
        if not it.get("body"):
            if fetched >= args.limit:
                continue
            texts = [page_text(it, last_hit)]
            fetched += 1
            page_done = True
        atts = [a for a in it.get("attachments", []) if a.get("url") and bare_name(a["name"]).lower().endswith(DOC_EXT)
                and not SKIP_NAME.search(a["name"])]
        if atts and fetched >= args.limit:
            continue  # 이번 몫을 다 썼다. 다음 실행에서 처리
        for n, att in enumerate(atts[:3]):
            cfile = CACHE / (re.sub(r"[^0-9A-Za-z가-힣_-]", "_", f"{key}__{n}") + ".txt")
            if cfile.exists():
                texts.append(cfile.read_text(encoding="utf-8"))
                continue
            data, st, note = fetch_pdf(it, att, last_hit)
            fetched += 1
            if not data:
                status, notes = st, notes + [note]
                continue
            try:
                t, _ = doc_text(data)
                cfile.write_text(t, encoding="utf-8")
                texts.append(t)
            except Exception as e:
                status, notes = "parse_failed", notes + [type(e).__name__]
        lines = lines_of("\n".join(texts))
        if status != "ok" and len(texts) > 1:
            status = "ok"  # 첨부 일부라도 읽었으면 완료로 본다
        if status != "ok" and not atts:
            status = "ok"  # 첨부가 없는 공고는 본문이 전부
        recs[key] = {"lines": lines, "status": status, "note": "; ".join(n for n in notes if n), "tried": str(date.today())}
        if page_done:
            recs[key]["page"] = True
        print(f"[{status}] {key} {it['title'][:40]} 줄 {len(lines)}")
        OUT.write_text(json.dumps(recs, ensure_ascii=False, indent=0), encoding="utf-8")
    OUT.write_text(json.dumps(recs, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"완료: {len(recs)}건 -> {OUT}")


if __name__ == "__main__":
    main()
