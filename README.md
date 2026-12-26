# kmong-automation-portfolio

엑셀·CSV·파이썬 반복업무 자동화 서비스(크몽)용 **샘플 패키지**와, 의료기기 월말 마감 SaaS **메디매치(MediMatch)** 데모·기획서를 모아 둔 비공개 저장소입니다.

> **모든 데이터는 100% 가상(더미)입니다.** 업체명·병원명·품목·수량·금액·날짜는 시연을 위해 만든 가상 값이며, 실제 회사·거래처·개인정보·API 키는 포함되어 있지 않습니다.

## 폴더 구조

```
.
├─ README.md                                 이 문서
├─ .gitignore
├─ kmong-automation-package/                 크몽 서비스 패키지 + 실행 가능한 가상 샘플 3종
│  ├─ README.md                              패키지 안내 (처음 읽는 순서)
│  ├─ 01-kmong-service-listing.md            서비스 제목·카테고리·태그, 3단계 패키지 표,
│  │                                         상세페이지 전문, 등록 전 체크리스트
│  ├─ 02-reply-templates-and-funnel.md       크몽 메시지 응대 템플릿 5종, 연결 퍼널 전략
│  └─ portfolio/                             Python 표준 라이브러리만으로 실행되는 샘플 3종
│     ├─ README.md                           실행 방법·검증 수치·고객 파일로 바꿀 때 수정 포인트
│     ├─ make_dummy_data.py                  가상 데이터 생성 → data/
│     ├─ sample1_merge_clean.py              매출 CSV 2개 병합·컬럼 통일·날짜 정규화·중복 제거
│     ├─ sample2_3way_reconcile.py           출고 ↔ 정산서 ↔ AR 원장 3-Way 대사 + 자동 원인 태그
│     ├─ sample3_monthly_report.py           거래처별 매출/입금/미수 합계 + 확인 필요 건 리포트
│     ├─ run_all.py                          위 4개를 순서대로 한 번에 실행
│     ├─ data/                               가상 입력 CSV 5개 + NOTICE.txt
│     └─ output/                             실행 결과 CSV·마크다운 7개
├─ medimatch-demo/
│  └─ index.html                             메디매치 데모 미니앱 (단일 HTML 파일)
└─ medical-saas-mvp-plan.md                  메디매치 MVP 기획서
```

## 샘플 3종 실행 방법

Python 3.8 이상만 있으면 됩니다. 별도로 설치할 라이브러리는 없습니다.

```bash
cd kmong-automation-package/portfolio
python3 run_all.py
```

실행하면 다음 순서로 스크립트가 돌아가고, 결과가 `portfolio/output/`에 다시 생성됩니다.

1. `make_dummy_data.py` — 가상 데이터 생성 (`data/`)
2. `sample1_merge_clean.py` — 거래처 매출 CSV 2개 병합·정리
3. `sample2_3way_reconcile.py` — 출고 ↔ 정산서 ↔ AR 원장 3-Way 대사
4. `sample3_monthly_report.py` — 거래처별 월말 마감 요약 리포트

개별 스크립트만 실행하려면 같은 폴더에서 `python3 sample1_merge_clean.py`처럼 실행합니다.

## 어떻게 보나요

- **크몽 등록용 원고**: `kmong-automation-package/01-kmong-service-listing.md`, `02-reply-templates-and-funnel.md`
- **포트폴리오 결과 화면**: `kmong-automation-package/portfolio/output/`의 요약 마크다운·CSV
  (`01_merge_summary.md`, `02_3way_reconcile_summary.md`, `03_monthly_summary_report.md` 등)
- **메디매치 데모**: `medimatch-demo/index.html`을 브라우저로 열기
- **메디매치 기획**: `medical-saas-mvp-plan.md`

## 데이터 고지

- 모든 데이터는 **100% 가상(더미)** 이며 실제 회사·거래처·개인정보는 일절 사용하지 않았습니다.
- 샘플 1(매출 CSV 2개)과 샘플 2·3(출고/정산서/AR 원장)은 서로 별개의 가상 데이터로, 두 데이터 세트의 숫자를 합산하지 않습니다.
- 결과물은 업무 검토를 돕는 보조 자료이며 회계·세무 확정·신고를 대행하지 않습니다.
