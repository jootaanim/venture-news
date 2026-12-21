# 모험자본 뉴스 — 작업 안내 (Claude용)

출자기관·LP 담당자를 위해 국내 출자사업(모펀드) 공고와 VC 뉴스를 모아 보여주는 공개 정적 사이트.
- 사이트: https://jootaanim.github.io/venture-news/
- 갱신: GitHub Actions `.github/workflows/collect.yml`가 15분마다(7·22·37·52분) 수집 → 일정 추출 → 사이트 빌드 → 커밋 → Pages 배포
- 실패 알림: 수집·추출 스텝은 `continue-on-error` 로 돌고, 잡 끝의 `수집·빌드 결과 요약` 스텝(`if: always()`)이 실패한 스텝(`outcome == 'failure'`)을 `$GITHUB_STEP_SUMMARY`·`::warning::`·job output(`failed`, `expected_failed`)으로 남긴다. `deploy` 뒤의 `notify-failure` 잡(`needs: [build, deploy]`, `if: always()`)이 예상 밖 실패(`failed` 비어 있지 않음)가 있을 때만 `exit 1` → 워크플로 failure → GitHub 실패 메일. 신한자산운용·신한벤처투자(해외 IP 차단, 매 실행)와 군인공제회 mmaa(해외 IP 간헐 시간 초과)는 `EXPECTED_FAILURES` 로 빼서 요약에만 남기고 알림에서는 제외한다.
- 이 문서는 새 세션(다른 계정 포함)이 바로 이어서 작업할 수 있도록 현재 상태와 지켜야 할 규칙을 적어 둔 것이다.

## 폴더
| 위치 | 내용 |
|---|---|
| `scripts/collect_*.py` | 기관별 수집기(19개). 결과는 `data/<이름>.json` |
| `scripts/collect_news.py` | 언론사 RSS 뉴스 → `data/news.json` |
| `scripts/extract_dates.py` | 공고 첨부파일(PDF·HWP·HWPX·DOCX·DOC)에서 접수마감 등 일정 추출 → `data/events.json` |
| `scripts/extract_results.py` | 선정결과 공고의 본문·첨부에서 운용사 이름 줄을 모아 `data/results_gp.json` |
| `scripts/update_kvic_opendata.py` | 공공데이터포털 모태펀드 자료 두 가지(자조합 운용사정보 3060708, 자조합 현황 15123555) 새 판 확인 → `data/manual/kvic_*.csv` |
| `scripts/build_site.py` | `site/template.html`에 자료를 넣어 `site/index.html` 생성, 운용사 검색 색인 `site/gp.json` 생성 |
| `scripts/backfill.py` | 과거 자료 한꺼번에 채우기(손으로 한 번 돌리는 용도) |
| `scripts/cabundle.py` | certifi + `certs/*.pem` 중간 인증서를 합친 CA 묶음 |
| `scripts/kdb_url.py` | 산업은행 공고 상세 주소(서명값 계산) |
| `scripts/run_kr_collectors.ps1` | (Windows PC·한국 IP) 신한자산운용·신한벤처투자·군인공제회 수집기 실행 → `data/` 변경 시 커밋·푸시. 로그 `logs/kr_collectors.log` |
| `scripts/register_kr_task.ps1` | 위 스크립트를 Windows 작업 스케줄러 `VentureNews-KR-Collectors`에 매시간 숨김 창으로 등록(현재 로그인 사용자, 원클릭) |
| `certs/` | 서버가 중간 인증서를 안 보내는 기관용 중간 인증서(수출입은행, 신한벤처투자, 한국벤처투자) |
| `site/template.html` | 화면 전체(HTML·CSS·JS 한 파일). 화면 수정은 여기서 |
| `docs/수집허용.md` | robots.txt가 막지만 운영자가 허용 답변을 받은 기관 기록 |
| `docs/설계.md` | 초기 설계 메모(2026-11-25). 일부 내용은 지금과 다름 |
| `mockup/` | 초기 화면 시안 |

## 출자기관과 수집기 (화면 버튼 이름)
| 기관 | 수집기 | 버튼 | 비고 |
|---|---|---|---|
| 한국벤처투자 | kvic | 모태 | 첨부파일은 robots.txt가 막아 일정 추출 안 함. 중간 인증서 certs/thawte_tls_rsa_ca_g1.pem |
| 한국성장금융 | kgrowth | 성장금융 | robots Crawl-Delay 60초 지킴. 오래 걸림 |
| 산업은행 | kdb | 산은 | 상세 주소는 kdb_url.py로 계산 |
| KIF | kif | KIF | |
| 수출입은행 | koreaexim | 수은 | 중간 인증서 certs/thawte_tls_rsa_ca_g1.pem |
| 교직원공제회 | ktcu | 교공 | |
| 군인공제회 | mmaa | 군공 | |
| 국민연금 | nps | 국민연금 | |
| 과학기술인공제회 | sema | 과기공 | 검색어로만 수집. 첨부는 robots가 막음 |
| 기업은행 | ibk | 기은 | 허용 답변으로 수집(docs/수집허용.md). 성장금융 글은 기은 버튼에서 제외 |
| 농업정책보험금융원 | apfs | 농금원 | 허용 답변으로 수집(docs/수집허용.md) |
| 신한자산운용 | shinhanam | 신한자산 | 글 번호를 거꾸로 따라 읽음 |
| 신한벤처투자 | shinhanvc | 신벤 | 중간 인증서 certs/sectigo_*.pem (2027-06 만료 예정) |
| 우리자산운용 | wooriam | 우리자산 | |
| IBK자산운용 | ibkasset | IBK자산 | 공지사항 목록 API(`/api/customer-center/notice?categoryId=3&page=N`, 0부터)·상세 `/customer-center/notice/{id}`·첨부 `/api/file/download/{파일번호}`. robots.txt는 400(없는 경로와 같은 응답), 해외 IP 접속됨. 2026-11-20 첫 출자사업 공고(IBK 지역혁신 모펀드) |
| 키움인베스트먼트 | kiwoom | 키움인베 | |
| 중소기업중앙회 | kbiz | 중기중앙회 | 노란우산 VC·PE∙VC 블라인드 펀드 공고. 입찰·사업공고 게시판(mnSeq=211)을 제목 검색 후 VC 펀드만 남김. 2024·2025년 VC 공고는 이 게시판에 없음 |
| 행정공제회(대한지방행정공제회) | poba | 행정공제회 | 공지사항 게시판 제목 검색(VC·벤처). 목록은 페이지 속 bbsMap JSON. 2020년 이후 VC 공고는 2024·2025년 2건 |
| 우정사업본부 | koreapost | 우정 | 자산운용시스템(kpasset.go.kr) 거래기관 선정공고. 서버가 구형 암호군(AES128-SHA)만 지원해 이 사이트에만 암호군을 낮춤(인증서 검증은 유지, 2026-12-03 운영자 승인). 게시판은 2026-06부터 |

추가하지 않은 기관: NH벤처투자, NH농협은행, 농협중앙회(공개 출자사업 공고를 찾지 못함).

## 반드시 지킬 규칙
1. **robots.txt와 Crawl-delay를 지킨다.** 예외는 운영자가 허용 답변을 받아 `docs/수집허용.md`에 적은 기관(기업은행, 농금원)뿐이다.
2. **User-Agent를 속이지 않는다.** 항상 `Mozilla/5.0 (compatible; venture-news-bot/0.1)`. 검색엔진 봇 흉내 금지.
3. **인증서 검증을 끄지 않는다**(`verify=False` 금지). 중간 인증서가 빠진 사이트는 `certs/`에 추가하고 `cabundle.py`를 쓴다.
4. **저작권:** 제목 + 원문 링크 + 자체 요약만 노출한다. 본문 전체를 사이트에 싣지 않는다.
5. 일정 날짜를 못 찾으면 추정하지 않는다. "접수마감일·접수일·접수일시·접수기간"은 접수마감으로 본다.
6. 개인정보를 사이트에 올리지 않는다.
7. 새 수집기는 증분 수집(이미 저장한 글을 만나면 멈춤), 기본 기간 6개월(`--since`), 요청 사이 지연, 실패해도 다른 기관은 계속(`continue-on-error`).

## 작업 방법
- 로컬 실행(Windows): `py scripts/collect_<이름>.py`, `py scripts/extract_dates.py`, `py scripts/build_site.py` 후 `site/index.html`을 브라우저로 확인.
- 의존성: `py -m pip install -r requirements.txt`
- 과거 자료 채우기: `py scripts/backfill.py --since 2024-01-01 <수집기 이름>`.
  성장금융은 `py scripts/collect_kgrowth.py --since 2024-01-01 --max-pages 200 --resume`(이미 받은 글은 건너뛰고 이어 받음).
  목록 페이지에서 끊기면 그 페이지부터 `--start-page N`으로 이어 받는다.
- 매시 봇이 `data/`를 커밋하므로 push가 거절되기 쉽다. 커밋은 **파일을 지정해서** 하고,
  거절되면 `git fetch && git rebase -X theirs origin/main && git push`. 백그라운드 작업이 data 파일을 쓰는 동안
  `--autostash`나 `git reset --hard`를 쓰지 않는다(작업 중인 파일이 되돌려진 적이 있음).
- 화면 확인 폭: 휴대폰 412px, 폴드 펼침 673·884px, 데스크톱 1440px.
  640px 이상은 왼쪽 출자사업·오른쪽 뉴스 2단, 그 미만은 1단. 900px 이하는 글자를 키우고 좌우 여백을 줄임.
  달력 칸(계획·접수·기타·마감·심사·발표)은 모두 같은 `.dots .dot` 칩이며 `fitCal()`이 글자 크기를 맞춘다.

## 운용사 검색 (site/gp.json, build_site.py가 만든다)
검색창 하나로 세 가지를 찾는다. `site/gp.json`은 처음 검색할 때만 내려받는다.
- `r`: 다른 기관 최종선정 공고(본문·첨부)에서 읽은 이름 줄(`data/results_gp.json`).
- `f`: 모태 자조합. 공공데이터포털 「한국벤처투자_한국모태펀드 자조합 현황」(15123555, 이용허락범위 제한 없음,
  `data/manual/kvic_jojohap.csv`)의 조합별 `[대표GP, 조합명, 조합결성일, 결성총액(억원)]` 1,446행. 운용사명·조합명 어느 쪽으로도 찾는다.
- `g`: 운용사 구분(벤처투자회사·신기술사 등). 「모태펀드 자조합 운용사정보」(3060708)에서 가져온다.
- `m`: 모태 선정결과 공고 ↔ 운용사 연결. 공고 본문에는 조합명이 없고(선정조합 수·출자요청액·최소결성규모뿐) 첨부는 robots.txt가 막는다.
  그래서 `data/news.json` 기사 제목에 운용사 이름과 그 공고 사업 이름(핵심 낱말)이 함께 나오고 공고일 -2~+12일 안에 실린 경우만 잇는다.
  화면에서도 '기사 제목으로 이어 둔 것'이라고 밝힌다. 오탐이 보이면 이 규칙(기간·낱말)만 고치면 된다.
- `n`: 기사 제목에 운용사 이름이 들어간 보도(최근 90일 수집분).
- `kd`: 자조합 자료의 기준일(판 이름은 `kn`). 포털 갱신은 연 1회, `update_kvic_opendata.py`가 30일에 한 번 새 판을 확인한다.

## 모태(한국벤처투자) 일정 — 첨부는 아직 막혀 있음 (2026-12-09)
- `kvic.or.kr/robots.txt`가 `/fileDown/`·`/upload/`를 막아 공고문 첨부를 받지 않는다(`extract_dates.py`의 SKIP_HOSTS).
  운영자가 한국벤처투자에 허용 문의를 해 두고 답변을 기다리는 중이다.
- 그래서 첨부를 못 읽은 공고는 게시글 본문(`body`)에서 일정을 찾는다(`body_events`). 본문에 날짜가 적혀 있을 때만 쓰고
  근거 문장 앞에 '본문'을 붙인다. 2026-12-09 확인: 모태 출자계획 공고 162건 중 본문에 접수마감 날짜가 있는 것은 없었다
  (일정은 첨부 공고문에만 있다). 본문 규칙은 다른 기관에도 같이 적용된다.
- 허용 답변을 받으면 `SKIP_HOSTS`에서 `www.kvic.or.kr`을 빼고 `PERMITTED_HOSTS`에 요청 간격과 함께 넣은 뒤
  `docs/수집허용.md`에 답변을 적고, `python scripts/extract_dates.py --since 2024-01-01 --only-source 한국벤처투자 --redo --limit 200`으로 다시 읽는다.
- 기업마당(bizinfo.go.kr) 재개시 공고도 살폈으나 2026년에는 한국벤처투자 공고가 없다(금융 10쪽·창업·경영 3쪽 확인, 2026-12-09).

## 상단 숫자 카드 (build_site.py의 stats → window.STATS)
- 이번 주 접수마감: 월~일 사이 접수마감 일정 수.
- 진행 중 출자사업: 최근 3개월(공고일 기준) 출자계획 공고 중, 이후 같은 사업(제목 핵심 낱말 60% 이상 겹침)의 선정결과 공고가 없고
  접수마감일로부터 3개월이 지나지 않은 것. 여러 기관이 같이 낸 사업은 한 번만. 카드를 누르면 목록이 열린다.
- 출자기관: 그 해 출자계획 공고를 올린 기관 수(중복 제거), 작년 수와 함께.
- 출자계획 총액: extract_dates.py가 공고문에서 읽은 '총 …억원'(events.json의 amount)을 더한다. 모태(첨부 못 읽음)·재공고·변경공고 제외,
  기관이 달라도 금액이 같고 제목이 겹치면 한 번만. 캐시만으로 다시 읽기: `py scripts/extract_dates.py --amount-from-cache`.

## 현재 상태 (2026-11-28)
- 모든 기관 2024-01-01부터 과거 자료 채움 완료. 단 한국성장금융·신한자산운용은 2026-11-28에 다시 채우는 중이었다
  (성장금융은 상세 1건 실패로 중단돼 수집기를 고친 뒤 재실행). `data/kgrowth.json`의 가장 오래된 글이
  2024년이 아니면 위 `--resume` 명령을 다시 돌린 뒤 `py scripts/extract_dates.py --since 2024-01-01 --limit 300`으로
  일정을 뽑는다(성장금융 첨부는 60초 간격이라 오래 걸리므로 백그라운드로).
- 달력의 접수마감 일정: 약 90건(첨부파일에서 추출).
