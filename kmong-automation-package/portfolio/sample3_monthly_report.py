#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
샘플 3. 월말 마감 요약 리포트 (거래처별 매출/입금/미수 + 확인 필요 건)
================================================================
입력
  - output/02_3way_reconcile_result.csv  (샘플 2 실행 결과 — 먼저 sample2를 실행해야 합니다)
  - data/ar_ledger.csv                   (AR 기준일 확인용)

하는 일
  1) 거래처별로 출고(매출)·정산·AR 청구·입금·미수 잔액을 집계
  2) 대사 상태별 건수와 '확인 필요 건'을 우선순위로 정리
  3) 마감 전 체크리스트와 거래처 입금 확인 안내 문구 초안을 자동 생성
  4) 마크다운 리포트 + CSV 2종 저장

출력 (output/ 폴더)
  - 03_monthly_summary_report.md      : 월말 마감 요약 리포트 (사람이 읽는 문서)
  - 03_monthly_summary_by_dealer.csv  : 거래처별 합계 표
  - 03_monthly_issues.csv             : 확인 필요 건 목록
"""
import csv
from collections import OrderedDict, defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = BASE_DIR / "output"

STATUS_PRIORITY = {
    "미정산 누락": 1, "출고 누락 의심": 2, "AR 원장만 존재": 3, "AR 원장 누락": 4,
    "단가·수량 차이": 5, "부분입금·미수 잔액": 6, "끝전 차이": 7, "정상 일치": 9,
}
STATUS_SHORT = {
    "미정산 누락": "미정산 누락", "출고 누락 의심": "출고 누락 의심", "AR 원장만 존재": "AR 누락",
    "AR 원장 누락": "AR 누락", "단가·수량 차이": "단가·수량 차이", "부분입금·미수 잔액": "부분입금·미수",
    "끝전 차이": "끝전 차이", "정상 일치": "정상",
}
CHECKLIST_ACTION = {
    "미정산 누락": "정산서 수신 확인 후 재대사",
    "출고 누락 의심": "출고 누락·타 거래처 출고·반품 여부 확인",
    "AR 원장만 존재": "AR 원장 청구 근거(출고·정산서) 확인",
    "AR 원장 누락": "AR 원장 등록 여부 확인",
    "단가·수량 차이": "반품·단가 합의 근거 확인 후 조정 전표",
    "부분입금·미수 잔액": "거래처에 입금 확인 안내 후 회수",
    "끝전 차이": "10원 미만 끝전 정리(마감 조정)",
}

DEALER_HEADER = ["거래처", "출고건수", "출고합계", "정산합계", "정산차이", "출고누락의심건수", "출고누락의심금액",
                 "AR청구금액", "AR입금금액", "AR미수잔액", "정상건수", "확인필요건수", "최대연체일수", "상태요약"]
ISSUE_HEADER = ["우선순위", "대사상태", "차이유형", "거래처", "납품처", "품목명", "출고번호", "정산번호",
                "출고합계", "정산합계", "금액차이", "AR잔액", "연체일수", "상세사유", "권장조치"]


def read_csv(path: Path, encoding="utf-8-sig"):
    with open(path, "r", encoding=encoding, newline="") as f:
        return list(csv.DictReader(f))


def to_int(value) -> int:
    s = str(value or "").strip().replace(",", "")
    if s in ("", "-"):
        return 0
    return int(float(s))


def num_or_blank(value):
    s = str(value or "").strip()
    return "" if s == "" else to_int(s)


def fmt(n) -> str:
    return f"{n:,}"


def sort_key(r):
    return (STATUS_PRIORITY.get(r["대사상태"], 50), -to_int(r["AR잔액"]) if r["AR잔액"] != "" else 0,
            r["출고번호"] or "9999", r["거래처"])


def main():
    result_path = OUT_DIR / "02_3way_reconcile_result.csv"
    if not result_path.exists():
        raise SystemExit("output/02_3way_reconcile_result.csv 가 없습니다. 먼저 sample2_3way_reconcile.py를 실행하세요.")

    rows = read_csv(result_path)
    ar_rows = read_csv(DATA_DIR / "ar_ledger.csv") if (DATA_DIR / "ar_ledger.csv").exists() else []
    base_date = sorted({r["기준일자"].strip() for r in ar_rows})[-1] if ar_rows else "-"
    settle_month = "2026-11"

    # ---- 거래처별 집계 -------------------------------------------------------
    dealers = OrderedDict()
    def ensure(dealer):
        if dealer not in dealers:
            dealers[dealer] = {
                "출고건수": 0, "출고합계": 0, "정산합계": 0, "정산차이": 0,
                "출고누락의심건수": 0, "출고누락의심금액": 0,
                "AR청구금액": 0, "AR입금금액": 0, "AR미수잔액": 0,
                "정상건수": 0, "확인필요건수": 0, "최대연체일수": 0, "상태카운트": defaultdict(int),
            }
        return dealers[dealer]

    for r in rows:
        d = ensure(r["거래처"])
        d["상태카운트"][r["대사상태"]] += 1
        if r["출고번호"]:
            d["출고건수"] += 1
            d["출고합계"] += to_int(r["출고합계"])
        if r["정산번호"]:
            d["정산합계"] += to_int(r["정산합계"])
        if r["금액차이"] != "":
            d["정산차이"] += to_int(r["금액차이"])
        if r["대사상태"] == "출고 누락 의심":
            d["출고누락의심건수"] += 1
            d["출고누락의심금액"] += to_int(r["정산합계"])
        if r["AR번호"]:
            d["AR청구금액"] += to_int(r["AR청구금액"])
            d["AR입금금액"] += to_int(r["AR입금금액"])
            d["AR미수잔액"] += to_int(r["AR잔액"])
        if r["대사상태"] == "정상 일치":
            d["정상건수"] += 1
        else:
            d["확인필요건수"] += 1
        if r["연체일수"] != "":
            d["최대연체일수"] = max(d["최대연체일수"], to_int(r["연체일수"]))

    # 정렬: 출고합계 큰 순
    dealer_names = sorted(dealers.keys(), key=lambda n: -dealers[n]["출고합계"])

    totals = {"출고건수": 0, "출고합계": 0, "정산합계": 0, "정산차이": 0, "출고누락의심건수": 0, "출고누락의심금액": 0,
              "AR청구금액": 0, "AR입금금액": 0, "AR미수잔액": 0, "정상건수": 0, "확인필요건수": 0, "최대연체일수": 0}
    for n in dealer_names:
        for k in totals:
            if k == "최대연체일수":
                totals[k] = max(totals[k], dealers[n][k])
            else:
                totals[k] += dealers[n][k]

    # ---- 거래처별 CSV --------------------------------------------------------
    by_dealer_path = OUT_DIR / "03_monthly_summary_by_dealer.csv"
    with open(by_dealer_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(DEALER_HEADER)
        for n in dealer_names:
            d = dealers[n]
            status_txt = " · ".join(f"{STATUS_SHORT.get(st, st)} {cnt}" for st, cnt in
                                    sorted(d["상태카운트"].items(), key=lambda x: STATUS_PRIORITY.get(x[0], 50)))
            w.writerow([n, d["출고건수"], d["출고합계"], d["정산합계"], d["정산차이"],
                        d["출고누락의심건수"], d["출고누락의심금액"], d["AR청구금액"], d["AR입금금액"], d["AR미수잔액"],
                        d["정상건수"], d["확인필요건수"], d["최대연체일수"], status_txt])
        w.writerow(["합계", totals["출고건수"], totals["출고합계"], totals["정산합계"], totals["정산차이"],
                    totals["출고누락의심건수"], totals["출고누락의심금액"], totals["AR청구금액"], totals["AR입금금액"],
                    totals["AR미수잔액"], totals["정상건수"], totals["확인필요건수"], totals["최대연체일수"], ""])

    # ---- 확인 필요 건 --------------------------------------------------------
    issues = sorted([r for r in rows if r["대사상태"] != "정상 일치"], key=sort_key)
    issues_path = OUT_DIR / "03_monthly_issues.csv"
    with open(issues_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(ISSUE_HEADER)
        for i, r in enumerate(issues, start=1):
            w.writerow([i, r["대사상태"], r["차이유형"], r["거래처"], r["납품처"], r["품목명"], r["출고번호"], r["정산번호"],
                        num_or_blank(r["출고합계"]), num_or_blank(r["정산합계"]), num_or_blank(r["금액차이"]),
                        num_or_blank(r["AR잔액"]), num_or_blank(r["연체일수"]), r["상세사유"], r["권장조치"]])

    # ---- 상태별 집계 ---------------------------------------------------------
    status_counts = defaultdict(int)
    status_amounts = defaultdict(lambda: {"ship": 0, "settle": 0, "diff": 0, "balance": 0})
    for r in rows:
        st = r["대사상태"]
        status_counts[st] += 1
        status_amounts[st]["ship"] += to_int(r["출고합계"])
        status_amounts[st]["settle"] += to_int(r["정산합계"])
        status_amounts[st]["diff"] += to_int(r["금액차이"])
        status_amounts[st]["balance"] += to_int(r["AR잔액"])

    # ---- 마크다운 리포트 -----------------------------------------------------
    md = []
    md.append(f"# {settle_month.replace('-', '년 ')}월 월말 마감 요약 리포트 (가상 데이터)\n")
    md.append("> 이 리포트는 포트폴리오 시연용 **가상 데이터**로 자동 생성되었습니다. 실제 회사·거래처와 무관합니다.  ")
    md.append(f"> 입력: `output/02_3way_reconcile_result.csv` (대사 {len(rows)}행) · AR 원장 기준일 {base_date} · 정산월 {settle_month}  ")
    md.append("> 생성 스크립트: `sample3_monthly_report.py`\n")

    md.append("## 1. 한눈에 보기\n")
    md.append("| 항목 | 값 |")
    md.append("| --- | ---: |")
    md.append(f"| 출고 건수 / 출고합계 | {totals['출고건수']}건 / **{fmt(totals['출고합계'])}원** |")
    md.append(f"| 정산서 반영 합계 | {fmt(totals['정산합계'])}원 (매칭 {sum(1 for r in rows if r['정산번호'] and r['출고번호'])}건 + 출고 누락 의심 {totals['출고누락의심건수']}건) |")
    md.append(f"| 정산-출고 차이 합계 | {fmt(totals['정산차이'])}원 (정산서·출고가 모두 있는 건 기준) |")
    md.append(f"| AR 청구금액 | {fmt(totals['AR청구금액'])}원 |")
    md.append(f"| AR 입금금액 | {fmt(totals['AR입금금액'])}원 |")
    md.append(f"| **AR 미수 잔액** | **{fmt(totals['AR미수잔액'])}원** |")
    md.append(f"| 정상 일치 | {totals['정상건수']}건 |")
    md.append(f"| **확인 필요** | **{totals['확인필요건수']}건** |")
    md.append("")

    md.append("## 2. 대사 상태별 요약\n")
    md.append("| 대사상태 | 건수 | 출고합계(원) | 정산합계(원) | 금액차이(원) | AR잔액(원) |")
    md.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for st, cnt in sorted(status_counts.items(), key=lambda x: STATUS_PRIORITY.get(x[0], 50)):
        a = status_amounts[st]
        md.append(f"| {st} | {cnt} | {fmt(a['ship'])} | {fmt(a['settle'])} | {fmt(a['diff'])} | {fmt(a['balance'])} |")
    md.append(f"| **합계** | **{len(rows)}** | **{fmt(totals['출고합계'])}** | **{fmt(totals['정산합계'])}** | **{fmt(totals['정산차이'])}** | **{fmt(totals['AR미수잔액'])}** |")
    md.append("")

    md.append("## 3. 거래처별 요약\n")
    md.append("| 거래처 | 출고건수 | 출고합계(원) | 정산차이(원) | 출고누락의심(원) | AR청구(원) | AR입금(원) | AR미수잔액(원) | 정상 | 확인필요 | 최대연체 | 상태 요약 |")
    md.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    for n in dealer_names:
        d = dealers[n]
        status_txt = " · ".join(f"{STATUS_SHORT.get(st, st)} {cnt}" for st, cnt in
                                sorted(d["상태카운트"].items(), key=lambda x: STATUS_PRIORITY.get(x[0], 50)))
        overdue = f"D+{d['최대연체일수']}" if d["최대연체일수"] > 0 else "-"
        md.append(f"| {n} | {d['출고건수']} | {fmt(d['출고합계'])} | {fmt(d['정산차이'])} | "
                  f"{fmt(d['출고누락의심금액']) if d['출고누락의심건수'] else '-'} | {fmt(d['AR청구금액'])} | {fmt(d['AR입금금액'])} | "
                  f"**{fmt(d['AR미수잔액'])}** | {d['정상건수']} | {d['확인필요건수']} | {overdue} | {status_txt} |")
    md.append(f"| **합계** | **{totals['출고건수']}** | **{fmt(totals['출고합계'])}** | **{fmt(totals['정산차이'])}** | **{fmt(totals['출고누락의심금액'])}** | "
              f"**{fmt(totals['AR청구금액'])}** | **{fmt(totals['AR입금금액'])}** | **{fmt(totals['AR미수잔액'])}** | "
              f"**{totals['정상건수']}** | **{totals['확인필요건수']}** | **D+{totals['최대연체일수']}** |  |")
    md.append("")
    md.append("> 참고: '출고누락의심(원)'은 정산서에만 있고 출고 파일에 없는 금액이라 정산차이 계산에는 넣지 않았습니다.\n")

    md.append(f"## 4. 확인 필요 건 목록 ({len(issues)}건 · 우선순위 순)\n")
    md.append("| 우선순위 | 대사상태 | 거래처 | 품목 | 출고금액(원) | 정산금액(원) | 금액차이(원) | AR잔액(원) | 연체 | 확인할 내용 | 권장 조치 |")
    md.append("| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |")
    for i, r in enumerate(issues, start=1):
        md.append(f"| {i} | {r['대사상태']}{' (' + r['차이유형'] + ')' if r['차이유형'] else ''} | {r['거래처']} | {r['품목명']} | "
                  f"{fmt(to_int(r['출고합계'])) if r['출고합계'] != '' else '-'} | {fmt(to_int(r['정산합계'])) if r['정산합계'] != '' else '-'} | "
                  f"{fmt(to_int(r['금액차이'])) if r['금액차이'] != '' else '-'} | {fmt(to_int(r['AR잔액'])) if r['AR잔액'] != '' else '-'} | "
                  f"{'D+' + r['연체일수'] if r['연체일수'] not in ('', '0') else '-'} | {r['상세사유']} | {r['권장조치']} |")
    md.append("")

    # ---- 거래처 입금 확인 안내 문구 초안 --------------------------------------
    md.append("## 5. 거래처 입금 확인 안내 문구 초안 (미수 잔액 있는 거래처)\n")
    md.append("> 실제 발송 전 금액·약정일을 한 번 더 확인하세요. 아래 문구는 가상 데이터 기준 자동 초안입니다.\n")
    for n in dealer_names:
        d = dealers[n]
        if d["AR미수잔액"] <= 0:
            continue
        items = [r for r in rows if r["거래처"] == n and r["AR잔액"] != "" and to_int(r["AR잔액"]) > 0]
        items.sort(key=lambda r: (STATUS_PRIORITY.get(r["대사상태"], 50), -to_int(r["AR잔액"])))
        md.append(f"### {n} — 미수 잔액 {fmt(d['AR미수잔액'])}원 ({len(items)}건)\n")
        md.append("```")
        md.append(f"안녕하세요, {n} 담당자님. {settle_month.replace('-', '년 ')}월분 정산 관련하여 확인 부탁드릴 금액이 있어 연락드립니다.")
        md.append("")
        md.append(f"■ {settle_month.replace('-', '년 ')}월 미수 잔액 합계: {fmt(d['AR미수잔액'])}원")
        for r in items:
            bal = to_int(r["AR잔액"])
            line = f"- {r['품목명']}"
            if r["출고번호"]:
                line += f" (출고 {r['출고번호']})"
            line += f": 청구 {fmt(to_int(r['AR청구금액']))}원 / 입금 {fmt(to_int(r['AR입금금액']))}원 / 잔액 {fmt(bal)}원"
            if r["대사상태"] == "단가·수량 차이":
                line += f" — {r['차이유형']} 건으로 정산서와 출고 금액이 다릅니다. 확인 후 조정 예정입니다."
            elif r["대사상태"] == "미정산 누락":
                line += " — 정산서가 아직 확인되지 않아, 정산서 수신 후 금액을 재안내드리겠습니다."
            elif r["대사상태"] == "부분입금·미수 잔액":
                line += f" — 약정일 {r['약정결제일']}" + (f" (기준일 D+{r['연체일수']})" if r["연체일수"] not in ("", "0") else "")
            elif r["대사상태"] == "끝전 차이":
                line += " — 10원 미만 끝전으로 사내 마감 조정 예정입니다."
            md.append(line)
        md.append("")
        md.append("위 내용 확인 후 회신 부탁드립니다. 감사합니다.")
        md.append("```")
        md.append("")

    md.append("## 6. 마감 전 체크리스트\n")
    for st, cnt in sorted(status_counts.items(), key=lambda x: STATUS_PRIORITY.get(x[0], 50)):
        if st == "정상 일치":
            continue
        amount = status_amounts[st]["balance"]
        md.append(f"- [ ] **{st} {cnt}건** (관련 AR잔액 {fmt(amount)}원) — {CHECKLIST_ACTION.get(st, '확인 필요')}")
    md.append("- [ ] AR 원장 잔액 = 청구금액 − 입금금액 전 건 일치 확인 (스크립트 실행 시 자동 검증)")
    md.append("- [ ] 조정 전표가 필요한 건은 담당자 확인 후 반영하고, 반영 후 3-Way 대사 재실행")
    md.append("")

    report_path = OUT_DIR / "03_monthly_summary_report.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    # ---- 콘솔 요약 -----------------------------------------------------------
    lines = ["=" * 68, "샘플 3. 월말 마감 요약 리포트 생성 완료", "=" * 68]
    lines.append(f"대상: {settle_month} / 대사 {len(rows)}행 / 거래처 {len(dealer_names)}곳 (AR 기준일 {base_date})")
    lines.append("")
    lines.append("[거래처별 요약]")
    for n in dealer_names:
        d = dealers[n]
        lines.append(f"  · {n:<14} 출고 {fmt(d['출고합계']):>12}원 / 입금 {fmt(d['AR입금금액']):>12}원 / "
                     f"미수 {fmt(d['AR미수잔액']):>10}원 / 정상 {d['정상건수']} · 확인필요 {d['확인필요건수']}")
    lines.append(f"  · {'합계':<14} 출고 {fmt(totals['출고합계']):>12}원 / 입금 {fmt(totals['AR입금금액']):>12}원 / "
                 f"미수 {fmt(totals['AR미수잔액']):>10}원 / 정상 {totals['정상건수']} · 확인필요 {totals['확인필요건수']}")
    lines.append("")
    lines.append("[확인 필요 건]")
    for i, r in enumerate(issues, start=1):
        lines.append(f"  {i:>2}. {r['대사상태']} — {r['거래처']} · {r['품목명']} — {r['권장조치']}")
    lines.append("")
    lines.append(f"저장: {report_path}")
    lines.append(f"      {by_dealer_path}")
    lines.append(f"      {issues_path}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
