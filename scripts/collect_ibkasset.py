"""IBK자산운용 출자사업(IBK 지역혁신 모펀드 위탁운용사 선정 등) 공고 수집기.

- 게시판: https://www.ibkasset.com/customer-center/notice (고객센터 > 공지사항, 공지 카테고리 categoryId=3)
- 목록은 화면이 부르는 JSON API: GET /api/customer-center/notice?categoryId=3&page=N (page는 0부터, 10건씩)
- 상세: https://www.ibkasset.com/customer-center/notice/{id} (서버가 HTML로 내려줌)
- 첨부: onclick="vinns.downloadFile('/api/file/download/24667')" → https://www.ibkasset.com/api/file/download/24667
- robots.txt는 400 Bad Request(없는 경로와 같은 응답), 페이지에 noindex 없음(2026-12-21 확인).
  Crawl-delay 없음. 요청 간격 1.5초.
- 해외 IP(미국 AWS)에서도 목록·상세·첨부 다운로드가 된다(2026-12-21 확인) → GitHub Actions에서 수집.
- 인증서 루트(OISTE Server Root RSA G1)가 certifi 2026.11.20부터 들어 있어 요구 버전을 지켜야 한다.
- 게시판에는 채용공고·입찰공고·언론보도 등 무관한 글이 섞여 있고, 출자사업 공고는 2026-11-20 첫 공고가
  2026-12-21 기준 유일하다. 제목 키워드로 출자사업 관련 공지만 남긴다.
- 기본 수집 기간: 최근 6개월(--since). 이미 저장한 글을 만나면 멈추는 증분 수집.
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

from cabundle import ca_bundle

CA = ca_bundle()  # certifi + certs/*.pem 중간 인증서를 더해 검증을 켠 채 접속
BASE = "https://www.ibkasset.com"
OUT = Path(__file__).resolve().parent.parent / "data" / "ibkasset.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; venture-news-bot/0.1)"}
DELAY = 1.5  # robots.txt에 Crawl-delay가 없어 서버 부담을 줄이려고 넉넉히 둔다(초)
KEYWORDS = ("위탁운용사", "위탁운용", "모펀드", "출자사업", "출자계획", "선정계획", "자펀드", "모태펀드", "지역혁신")
EXCLUDE = re.compile(r"채용|입찰|해외\s*위탁운용|공모펀드|ETF|판매")


def get_json(path, **params):
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE}{path}", params=params, headers=HEADERS, timeout=30, verify=CA)
            r.raise_for_status()
            data = r.json()
            if data.get("code") != "0000":
                raise RuntimeError(f"API 오류: {data.get('code')} {data.get('message')}")
            return data["data"]
        except (requests.RequestException, ValueError) as e:
            print(f"  요청 실패({attempt + 1}/3): {e}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"요청 3회 실패: {path} {params}")


def get_html(path):
    for attempt in range(3):
        try:
            r = requests.get(f"{BASE}{path}", headers=HEADERS, timeout=30, verify=CA)
            r.raise_for_status()
            return r.content.decode("utf-8", errors="replace")
        except requests.RequestException as e:
            print(f"  요청 실패({attempt + 1}/3): {e}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"요청 3회 실패: {path}")


def clean(s):
    return re.sub(r"\s+", " ", s.replace("​", "")).strip()


def relevant(title):
    return any(k in title for k in KEYWORDS) and not EXCLUDE.search(title)


def classify(title):
    if "질의" in title or "FAQ" in title:
        return "질의응답"
    if "접수" in title:
        return "접수현황"
    if "서류" in title and "결과" in title:
        return "서류결과"
    if "선정" in title and "결과" in title:
        return "선정결과"
    if any(k in title for k in ("계획", "공고", "설명회", "모집", "공모")):
        return "출자계획"
    return "기타"


def body_text(node):
    """본문 HTML은 글자마다 <span>으로 쪼개져 있어, 문단(<p>·<br>)만 줄을 바꿔 이어 붙인다."""
    for br in node.find_all("br"):
        br.replace_with("\n")
    for el in node.find_all(["p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]):
        el.append("\n")
    text = node.get_text("")
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def parse_detail(html):
    soup = BeautifulSoup(html, "html.parser")
    t = soup.select_one("h3.notice-tit")
    d = soup.select_one("div.post_header span")
    node = soup.select_one("div.post_content")
    files = []
    for a in soup.select("ul.post-attach-file a[onclick]"):
        m = re.search(r"/api/file/download/\d+", a.get("onclick", ""))
        if not m:
            continue
        name = a.get("download") or a.get_text(" ", strip=True)
        files.append({"name": clean(name) or "첨부파일", "url": f"{BASE}{m.group(0)}"})
    pub = None
    if d:
        m = re.search(r"\d{4}-\d{2}-\d{2}", d.get_text())
        pub = m.group(0) if m else None
    return {"title": clean(t.get_text()) if t else "", "published": pub,
            "attachments": files, "body": body_text(node) if node else ""}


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
    ap.add_argument("--max-pages", type=int, default=15)
    args = ap.parse_args()

    items = load()
    new_count = 0
    stop = False
    for page in range(args.max_pages):
        if page:
            time.sleep(DELAY)
        data = get_json("/api/customer-center/notice", categoryId=3, page=page)
        rows = data.get("content") or []
        if not rows:
            break
        print(f"{page + 1}번째 목록: {len(rows)}건 ({rows[-1]['createdAt']} ~ {rows[0]['createdAt']})")
        for r in rows:
            posted = (r.get("createdAt") or "")[:10]
            if r["id"] in items:
                stop = True  # 이미 저장한 글을 만나면 그보다 오래된 글은 처리한 것
                break
            if posted < args.since:
                stop = True
                break
            if not relevant(clean(r["title"])):
                continue
            time.sleep(DELAY)
            d = parse_detail(get_html(f"/customer-center/notice/{r['id']}"))
            title = d["title"] or clean(r["title"])
            items[r["id"]] = {"id": r["id"], "source": "IBK자산운용", "kind": "notice",
                              "category": classify(title), "title": title,
                              "published": d["published"] or posted,
                              "url": f"{BASE}/customer-center/notice/{r['id']}",
                              "attachments": d["attachments"], "body": d["body"]}
            new_count += 1
        if stop or data.get("isLast"):
            break
    save(items)
    print(f"완료: 신규 {new_count}건, 전체 {len(items)}건 -> {OUT}")


if __name__ == "__main__":
    main()
