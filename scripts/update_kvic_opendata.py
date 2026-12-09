"""공공데이터포털의 모태펀드 관련 파일데이터 두 가지를 새 판이 나오면 내려받는다.

1) 3060708 「한국벤처투자_모태펀드 자조합 운용사정보」: 운용사명·운용사 구분·자조합 규모 → data/manual/kvic_gp_opendata.csv
2) 15123555 「한국벤처투자_한국모태펀드 자조합 현황」: 조합명·대표GP·조합결성일·결성총액 → data/manual/kvic_jojohap.csv

- 두 자료 모두 이용허락범위 제한 없음(공공데이터포털 표기). robots.txt는 Googlebot에만 일부 경로 제한, 일반 봇은 제한 없음.
- 포털 화면의 다운로드 버튼과 같은 순서: 파일 정보 조회(selectFileDataDownload.do) -> 파일 받기(fileDownload.do).
- 확인 주기: 3060708은 7일에 한 번, 15123555는 30일에 한 번(포털 갱신 주기는 연간). 받은 파일이 CSV가 아니거나
  머리글이 다르면 기존 파일을 그대로 둔다.
- 결과: data/manual/<이름>.csv 와 data/manual/<이름>.json({"name": 판 이름, "asof": 기준일, "checked": 확인일})
"""
import csv
import io
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
MANUAL = ROOT / "data" / "manual"
BASE = "https://www.data.go.kr"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; venture-news-bot/0.1)"}

# (공공데이터포털 publicDataPk, publicDataDetailPk(uddi), 저장 이름, 확인 주기(일), 머리글에 꼭 있어야 하는 열)
DATASETS = [
    ("3060708", "uddi:8901a460-b11f-44fa-8029-ddaf81cc9bed", "kvic_gp_opendata", 7, ["연번", "펀드운용사명"]),
    ("15123555", "uddi:ffa93d20-e887-4c9e-a07f-ccece7d73d08", "kvic_jojohap", 30, ["연번", "조합명"]),
]


def update(pk, detail, stem, days, head, session):
    csv_path = MANUAL / f"{stem}.csv"
    meta_path = MANUAL / f"{stem}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    if meta.get("checked", "") > str(date.today() - timedelta(days=days)):
        print(f"[{pk}] 최근 확인({meta['checked']}) — 건너뜀")
        return
    info = session.get(f"{BASE}/tcs/dss/selectFileDataDownload.do",
                       params={"recommendDataYn": "Y", "publicDataPk": pk, "publicDataDetailPk": detail},
                       timeout=60).json()
    name = (info.get("dataSetFileDetailInfo") or {}).get("dataNm", "")
    if not info.get("status") or not info.get("atchFileId"):
        print(f"[{pk}] 파일 정보를 받지 못함", file=sys.stderr)
        return
    m = re.search(r"(20\d\d)(\d\d)(\d\d)$", name)
    asof = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
    meta["checked"] = str(date.today())
    if name and name == meta.get("name") and csv_path.exists():
        print(f"[{pk}] 새 판 없음({name})")
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    time.sleep(2)
    r = session.get(f"{BASE}/cmm/cmm/fileDownload.do",
                    params={"atchFileId": info["atchFileId"], "fileDetailSn": info.get("fileDetailSn", "1")},
                    timeout=120)
    try:
        text = r.content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = r.content.decode("cp949", errors="strict")
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 100 or not all(h in "".join(rows[0]) for h in head):
        print(f"[{pk}] CSV가 아닌 응답 또는 형식 변경 — 기존 파일 유지 ({r.status_code}, {r.headers.get('content-type')})",
              file=sys.stderr)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    csv_path.write_text(text, encoding="utf-8-sig", newline="")
    meta.update({"name": name, "asof": asof})
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{pk}] 갱신: {name} ({len(rows) - 1}행)")


def main():
    s = requests.Session()
    s.headers.update(HEADERS)
    MANUAL.mkdir(parents=True, exist_ok=True)
    for pk, detail, stem, days, head in DATASETS:
        update(pk, detail, stem, days, head, s)


if __name__ == "__main__":
    main()
