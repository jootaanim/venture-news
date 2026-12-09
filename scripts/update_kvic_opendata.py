"""공공데이터포털 '한국벤처투자_모태펀드 자조합 운용사정보'(publicDataPk 3060708)를 새 판이 나오면 내려받는다.

- 이용허락 제한 없음(공공데이터포털 표기). robots.txt는 Googlebot에만 일부 경로 제한, 일반 봇은 제한 없음.
- 포털 화면의 다운로드 버튼과 같은 순서: 파일 정보 조회(selectFileDataDownload.do) -> 파일 받기(fileDownload.do).
- 확인은 7일에 한 번만 한다(포털 갱신 주기는 월간). 받은 파일이 CSV가 아니거나 머리글이 다르면 기존 파일을 그대로 둔다.
- 결과: data/manual/kvic_gp_opendata.csv, data/manual/kvic_gp_opendata.json({"name": 판 이름, "asof": 기준일, "checked": 확인일})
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
CSV = ROOT / "data" / "manual" / "kvic_gp_opendata.csv"
META = ROOT / "data" / "manual" / "kvic_gp_opendata.json"
BASE = "https://www.data.go.kr"
PK, DETAIL = "3060708", "uddi:8901a460-b11f-44fa-8029-ddaf81cc9bed"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; venture-news-bot/0.1)"}
HEAD = ["연번", "펀드운용사명"]  # 머리글 확인용(앞부분만)


def main():
    meta = json.loads(META.read_text(encoding="utf-8")) if META.exists() else {}
    if meta.get("checked", "") > str(date.today() - timedelta(days=7)):
        print(f"최근 확인({meta['checked']}) — 건너뜀")
        return
    s = requests.Session()
    s.headers.update(HEADERS)
    info = s.get(f"{BASE}/tcs/dss/selectFileDataDownload.do",
                 params={"recommendDataYn": "Y", "publicDataPk": PK, "publicDataDetailPk": DETAIL}, timeout=60).json()
    name = (info.get("dataSetFileDetailInfo") or {}).get("dataNm", "")
    if not info.get("status") or not info.get("atchFileId"):
        print("파일 정보를 받지 못함", file=sys.stderr)
        return
    m = re.search(r"(20\d\d)(\d\d)(\d\d)$", name)
    asof = f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""
    meta["checked"] = str(date.today())
    if name and name == meta.get("name") and CSV.exists():
        print(f"새 판 없음({name})")
        META.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    time.sleep(2)
    r = s.get(f"{BASE}/cmm/cmm/fileDownload.do",
              params={"atchFileId": info["atchFileId"], "fileDetailSn": info.get("fileDetailSn", "1")}, timeout=120)
    try:
        text = r.content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = r.content.decode("cp949", errors="strict")
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 100 or not all(h in "".join(rows[0]) for h in HEAD):
        print(f"CSV가 아닌 응답 또는 형식 변경 — 기존 파일 유지 ({r.status_code}, {r.headers.get('content-type')})", file=sys.stderr)
        META.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        return
    CSV.write_text(text, encoding="utf-8-sig", newline="")
    meta.update({"name": name, "asof": asof})
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"갱신: {name} ({len(rows) - 1}행)")


if __name__ == "__main__":
    main()
