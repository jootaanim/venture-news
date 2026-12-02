"""행정공제회(대한지방행정공제회, POBA) VC 블라인드 펀드 운용사 선정 공고 수집기.

- 게시판: 공지사항 https://www.poba.or.kr/bbs/selectNttList?sechBbsSeq=10
  (robots.txt 없음 = 제한 없음. 목록은 페이지 안의 bbsMap JSON으로 내려온다)
- 공지사항에는 회원 안내·이벤트, 주식·채권·헤지펀드 등 다른 위탁운용사 공고도 섞여 있어
  제목 검색(VC·벤처)으로 후보를 받은 뒤 VC·벤처가 들어간 글만 남긴다.
- 상세: /bbs/selectNttDetail?sechBbsSeq=10&sechBbstSeq=번호
  첨부: /bbs/downloadDetail?sechAtchFileSeq=암호화번호&detailYn=Y&bbsSeq=10 (GET)
- 기본 수집 기간: 최근 6개월(--since). 이미 저장한 글은 다시 열지 않는다. 요청 간격 2초.
"""
import argparse
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

import requests

BASE = "https://www.poba.or.kr"
LIST = "/bbs/selectNttList"
DETAIL = "/bbs/selectNttDetail"
OUT = Path(__file__).resolve().parent.parent / "data" / "poba.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; venture-news-bot/0.1)"}
DELAY = 2.0
QUERIES = ("VC", "벤처")
KEEP = re.compile(r"VC|벤처")
DROP = re.compile(r"헤지|주식|채권|부동산|인프라|리츠|REITs|CLO")


def bbs_map(path, **params):
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE}{path}", params={"sechBbsSeq": 10, **params}, headers=HEADERS, timeout=40)
            r.raise_for_status()
            m = re.search(r"var bbsMap = (\{.*?\});\s*\n", r.text, re.S)
            if not m:
                raise RuntimeError("bbsMap 없음(페이지 구조가 바뀐 듯)")
            return json.loads(m.group(1))["bbsDvo"]
        except requests.RequestException as e:
            print(f"  요청 실패({attempt + 1}/3): {e}", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"요청 3회 실패: {path} {params}")


def classify(title):
    if "결과" in title:
        return "선정결과"
    if "질의" in title or "FAQ" in title:
        return "질의응답"
    if any(k in title for k in ("공고", "모집", "공모", "계획")):
        return "출자계획"
    return "기타"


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
    args = ap.parse_args()

    items = load()
    cand = {}
    for i, q in enumerate(QUERIES):
        if i:
            time.sleep(DELAY)
        for x in bbs_map(LIST, sechWrdTySeCd="T", sechWrd=q, sechPageSize=50)["nttDvoList"]:
            cand[x["bbstSeq"]] = x
    pick = [x for x in cand.values() if x["bbstSeq"] not in items and x["rgstDt"] >= args.since
            and KEEP.search(x["bbstSj"]) and not DROP.search(x["bbstSj"])]
    print(f"검색 후보 {len(cand)}건 중 기간 내 신규 VC 공고 {len(pick)}건")
    new_count = 0
    for x in sorted(pick, key=lambda x: x["rgstDt"], reverse=True):
        time.sleep(DELAY)
        try:
            d = bbs_map(DETAIL, sechBbstSeq=x["bbstSeq"])
        except RuntimeError as e:
            print(f"  {x['bbstSeq']} 건너뜀: {e}", file=sys.stderr)
            continue
        files = [{"name": a["realAtchFileNm"],
                  "url": f"{BASE}/bbs/downloadDetail?sechAtchFileSeq={quote(a['strAtchFileSeq'], safe='')}&detailYn=Y&bbsSeq=10"}
                 for a in (d.get("atchDvoList") or []) if a.get("dltYn") != "Y"]
        sid = x["bbstSeq"]
        items[sid] = {"id": sid, "source": "행정공제회", "kind": "notice", "category": classify(x["bbstSj"]),
                      "title": x["bbstSj"].strip(" []"), "published": x["rgstDt"],
                      "url": f"{BASE}{DETAIL}?sechBbsSeq=10&sechBbstSeq={sid}", "attachments": files}
        new_count += 1
        print(f"  {x['rgstDt']} {x['bbstSj'][:60]} (첨부 {len(files)}개)")
    save(items)
    print(f"완료: 신규 {new_count}건, 전체 {len(items)}건 -> {OUT}")


if __name__ == "__main__":
    main()
