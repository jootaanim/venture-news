"""중소기업중앙회(노란우산공제) 국내 블라인드 VC·PE·VC 펀드 위탁운용사 선정 공고 수집기.

- 게시판: 중소기업중앙회 '입찰·사업공고' https://www.kbiz.or.kr/ko/contents/bbs/list.do?mnSeq=211
  (robots.txt: 이 게시판과 /download.do는 허용. 막힌 곳은 로그인·회원·청렴정보공개 등)
- 이 게시판에는 용역 입찰, 주식·채권·부동산 위탁운용사 선정 등도 섞여 있어
  제목 검색(펀드·VC·벤처)으로 후보를 좁힌 뒤 VC가 들어간 펀드 공고만 남긴다.
- 상세: https://www.kbiz.or.kr/ko/contents/bbs/view.do?seq=번호&mnSeq=211 (첨부파일 주소도 여기서 읽는다)
- 기본 수집 기간: 최근 6개월(--since). 이미 저장한 글은 다시 열지 않는다. 요청 간격 2초.
"""
import argparse
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://www.kbiz.or.kr"
LIST = "/ko/contents/bbs/list.do"
VIEW = "/ko/contents/bbs/view.do?seq={}&mnSeq=211"
OUT = Path(__file__).resolve().parent.parent / "data" / "kbiz.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; venture-news-bot/0.1)"}
DELAY = 2.0
PAGE_SIZE = 50
QUERIES = ("펀드", "VC", "벤처")
# 남길 글: VC·벤처가 들어간 펀드 공고, 또는 PE·VC를 함께 뽑는 '국내 블라인드 펀드' 공고
KEEP = re.compile(r"VC|벤처|국내 블라인드 펀드")
# 뺄 글: 용역 입찰·평가기관·사무관리, 주식·채권·부동산 등 다른 자산 위탁
DROP = re.compile(r"입찰|평가기관|평가 및|성과평가|사무관리|부동산|채권|주식|인수금융|헤지|인프라|멀티에셋")


def get(path, **params):
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE}{path}", params=params, headers=HEADERS, timeout=40)
            r.raise_for_status()
            return r.content.decode("utf-8", errors="replace")
        except requests.RequestException as e:
            print(f"  요청 실패({attempt + 1}/3): {e}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"요청 3회 실패: {path} {params}")


def clean(s):
    return re.sub(r"\s+", " ", s.replace("﻿", "").replace("​", "")).strip()


def relevant(title):
    return bool(KEEP.search(title)) and not DROP.search(title)


def classify(title):
    if "결과" in title:
        return "선정결과"
    if "질의" in title or "FAQ" in title:
        return "질의응답"
    if "접수" in title and "현황" in title:
        return "접수현황"
    if any(k in title for k in ("공고", "모집", "공모", "계획")):
        return "출자계획"
    return "기타"


def parse_list(html):
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("table tbody tr"):
        sp = tr.select_one("td.subject span[onclick]")
        d = tr.select_one("td.date")
        m = re.search(r"goView\((\d+)", sp["onclick"]) if sp else None
        if not (m and d):
            continue
        rows.append({"id": int(m.group(1)), "title": clean(sp.get_text(" ")),
                     "published": d.get_text(strip=True).replace(".", "-"),
                     "pinned": "notice" in (tr.get("class") or [])})
    return rows


def parse_detail(html):
    soup = BeautifulSoup(html, "html.parser")
    files = []
    for li in soup.select("div.file-wrap li"):
        a = li.select_one("a[href*='download.do']")
        em = li.select_one("em")
        if not a:
            continue
        name = clean(em.get_text(" ")) if em else "첨부파일"
        name = re.sub(r"\s*\(\s*[\d.,]+\s*[KMG]?B\)\s*$", "", name)  # 끝의 '(651.5 KB)' 제거
        files.append({"name": name, "url": BASE + a["href"]})
    return {"attachments": files}


def load():
    if OUT.exists():
        return {it["id"]: it for it in json.loads(OUT.read_text(encoding="utf-8"))}
    return {}


def save(items):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    data = sorted(items.values(), key=lambda x: (x["published"], x["id"]), reverse=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default=str(date.today() - timedelta(days=183)))
    ap.add_argument("--max-pages", type=int, default=3, help="검색어마다 읽을 최대 페이지(한 페이지 50건)")
    args = ap.parse_args()

    items = load()
    cand = {}
    first = True
    for q in QUERIES:
        for page in range(1, args.max_pages + 1):
            if not first:
                time.sleep(DELAY)
            first = False
            rows = parse_list(get(LIST, pg=page, pgSz=PAGE_SIZE, mnSeq=211, schFld="ttl", schTxt=q))
            for r in rows:
                cand.setdefault(r["id"], r)
            normal = [r for r in rows if not r["pinned"]]
            if len(normal) < PAGE_SIZE or all(r["published"] < args.since for r in normal):
                break
    pick = [r for r in cand.values() if r["id"] not in items and r["published"] >= args.since and relevant(r["title"])]
    print(f"검색 후보 {len(cand)}건 중 기간 내 신규 VC 펀드 공고 {len(pick)}건")
    new_count = 0
    for r in sorted(pick, key=lambda x: x["published"], reverse=True):
        time.sleep(DELAY)
        try:
            detail = parse_detail(get(VIEW.format(r["id"]).split("?")[0], seq=r["id"], mnSeq=211))
        except RuntimeError as e:  # 한 글이 안 열려도 나머지는 계속(다음 실행 때 다시 시도)
            print(f"  seq={r['id']} 건너뜀: {e}", file=sys.stderr)
            continue
        items[r["id"]] = {"id": r["id"], "source": "중소기업중앙회", "kind": "notice",
                          "category": classify(r["title"]), "title": re.sub(r"^\[[^\]]*\]\s*", "", r["title"]),
                          "published": r["published"], "url": BASE + VIEW.format(r["id"]), **detail}
        new_count += 1
        print(f"  {r['published']} {r['title'][:60]} (첨부 {len(detail['attachments'])}개)")
    save(items)
    print(f"완료: 신규 {new_count}건, 전체 {len(items)}건 -> {OUT}")


if __name__ == "__main__":
    main()
