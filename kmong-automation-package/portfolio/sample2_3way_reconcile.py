#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
샘플 2. 출고 ↔ 정산서 ↔ AR 원장 3-Way 대사 + 자동 원인 태그
================================================================
입력 (data/ 폴더)
  - shipments.csv   (출고 내역)
  - settlements.csv (거래처·간납사 정산서)
  - ar_ledger.csv   (AR = 외상매출금 원장, 기준일 2026-12-25)

매칭 기준
  - 출고 ↔ 정산서 : (거래처, 품목코드)
  - 출고 ↔ AR 원장 : (거래처, 품목코드)
  - 정산서에만 있고 출고에 없는 건은 '출고 누락 의심'으로 별도 표시
  - AR 원장에만 있고 출고·정산서에 없는 건은 무시하지 않고 'AR 원장만 존재'로 표시

자동 원인 태그 (우선순위 순)
  1) 미정산 누락        : 출고는 있는데 정산서가 없음
  2) 출고 누락 의심      : 정산서에는 있는데 출고 파일에 없음
  3) 단가·수량 차이      : 정산 수량 또는 정산 단가가 출고와 다름 (차이유형: 수량 차이 / 단가 차이 / 수량·단가 차이)
  4) 끝전 차이           : 수량·단가·청구는 같고 금액 차이가 10원 이하 (10원 미만 절사 등)
  5) 부분입금·미수 잔액  : 출고·정산·AR 청구는 일치하나 입금이 일부만 됨
  6) 정상 일치           : 출고·정산서·AR 입금까지 전액 일치

출력 (output/ 폴더)
  - 02_3way_reconcile_result.csv
  - 02_3way_reconcile_summary.md
"""
import csv
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = BASE_DIR / "output"

STATUS_ORDER = ["미정산 누락", "출고 누락 의심", "AR 원장만 존재", "단가·수량 차이", "부분입금·미수 잔액", "끝전 차이", "정상 일치"]
STATUS_PRIORITY = {s: i for i, s in enumerate(STATUS_ORDER)}

ACTION = {
    "미정산 누락": "거래처·간납사에 정산서 수신 여부 확인 후 재대사",
    "출고 누락 의심": "정산서만 존재 — 출고 누락·타 거래처 출고·반품 여부 확인",
    "AR 원장만 존재": "출고·정산서 누락 여부 확인 후 AR 원장 대조",
    "단가·수량 차이": "차이 원인(반품·할인·단가 변경) 확인 후 출고/매출/AR 조정 전표",
    "부분입금·미수 잔액": "미수 잔액 입금 확인 및 거래처 안내",
    "끝전 차이": "10원 미만 끝전 — 마감 조정(끝전 정리)으로 일괄 처리",
    "정상 일치": "조치 불필요 — 마감 확정",
}

OUT_HEADER = [
    "대사상태", "차이유형", "출고번호", "정산번호", "AR번호", "거래처", "납품처", "품목코드", "품목명", "출고일",
    "출고수량", "정산수량", "수량차이", "출고단가", "정산단가", "단가차이",
    "출고합계", "정산합계", "금액차이", "AR청구금액", "AR입금금액", "AR잔액",
    "약정결제일", "연체일수", "상세사유", "권장조치",
]


def read_csv(path: Path):
    if not path.exists():
        raise FileNotFoundError(f"입력 파일이 없습니다: {path} (먼저 make_dummy_data.py를 실행하세요)")
    for enc in ("utf-8-sig", "cp949"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return list(csv.DictReader(f))
        except UnicodeDecodeError:
            continue
    raise ValueError(f"인코딩을 확인할 수 없습니다: {path.name}")


def to_int(value) -> int:
    s = str(value or "").strip().replace(",", "").replace("원", "").replace(" ", "")
    return int(s) if s not in ("", "-") else 0


def parse_date(text: str):
    text = (text or "").strip()
    if not text:
        return None
    s = text.replace(".", "-").replace("/", "-")
    y, m, d = (int(x) for x in s.split("-"))
    return date(y, m, d)


def fmt(n) -> str:
    return f"{n:,}"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    shipments = read_csv(DATA_DIR / "shipments.csv")
    settlements = read_csv(DATA_DIR / "settlements.csv")
    ar_rows = read_csv(DATA_DIR / "ar_ledger.csv")

    # ---- 인덱스 구성 --------------------------------------------------------
    settle_idx = defaultdict(list)
    for r in settlements:
        settle_idx[(r["거래처"].strip(), r["품목코드"].strip())].append(r)
    ar_idx = defaultdict(list)
    for r in ar_rows:
        ar_idx[(r["거래처"].strip(), r["품목코드"].strip())].append(r)
    ar_base_dates = sorted({r["기준일자"].strip() for r in ar_rows})
    base_date = parse_date(ar_base_dates[-1]) if ar_base_dates else None

    used_settle = set()
    used_ar = set()
    results = []

    # ---- 출고 기준 대사 ------------------------------------------------------
    for s in shipments:
        dealer = s["거래처"].strip()
        code = s["품목코드"].strip()
        key = (dealer, code)

        ship_qty = to_int(s["출고수량"])
        ship_price = to_int(s["출고단가"])
        ship_total = to_int(s["출고합계"])

        settle_list = settle_idx.get(key, [])
        settle = settle_list[0] if settle_list else None
        if settle:
            used_settle.add(id(settle))

        ar_list = ar_idx.get(key, [])
        ar = ar_list[0] if ar_list else None
        if ar:
            used_ar.add(id(ar))

        # AR 값 정리 (잔액 = 청구 - 입금 검증)
        ar_fields = {"AR번호": "", "총청구": 0, "총입금": 0, "잔액": 0, "약정일": "", "최근입금일": "", "연체일수": ""}
        if ar:
            invoice = to_int(ar["청구금액"])
            collected = to_int(ar["입금금액"])
            balance = to_int(ar["잔액"])
            if balance != invoice - collected:
                print(f"[주의] AR 원장 잔액 불일치: {ar['AR번호']} (잔액 {fmt(balance)} / 청구-입금 {fmt(invoice - collected)})")
            due = parse_date(ar["약정결제일"])
            overdue = ""
            if balance > 0 and due and base_date:
                overdue = max(0, (base_date - due).days)
            ar_fields = {"AR번호": ar["AR번호"].strip(), "총청구": invoice, "총입금": collected,
                         "잔액": balance, "약정일": ar["약정결제일"].strip(),
                         "최근입금일": ar["최근입금일"].strip(), "연체일수": overdue}

        # 기본값
        rec = {
            "대사상태": "", "차이유형": "",
            "출고번호": s["출고번호"].strip(), "정산번호": settle["정산번호"].strip() if settle else "",
            "AR번호": ar_fields["AR번호"], "거래처": dealer, "납품처": s["납품처"].strip(),
            "품목코드": code, "품목명": s["품목명"].strip(), "출고일": s["출고일"].strip(),
            "출고수량": ship_qty, "정산수량": "", "수량차이": "",
            "출고단가": ship_price, "정산단가": "", "단가차이": "",
            "출고합계": ship_total, "정산합계": "", "금액차이": "",
            "AR청구금액": ar_fields["총청구"], "AR입금금액": ar_fields["총입금"], "AR잔액": ar_fields["잔액"],
            "약정결제일": ar_fields["약정일"], "연체일수": ar_fields["연체일수"],
            "상세사유": "", "권장조치": "",
        }

        # (1) 미정산 누락
        if settle is None:
            rec["대사상태"] = "미정산 누락"
            if ar:
                rec["상세사유"] = (f"정산서에 해당 품목 없음 — 출고 {fmt(ship_total)}원 미정산 상태"
                              f"(AR 청구 {fmt(ar_fields['총청구'])}원, 잔액 {fmt(ar_fields['잔액'])}원"
                              + (f", 약정일 D+{ar_fields['연체일수']}" if ar_fields["연체일수"] != "" else "") + ")")
            else:
                rec["상세사유"] = f"정산서·AR 원장 모두에서 확인되지 않음 — 출고 {fmt(ship_total)}원"
            rec["권장조치"] = ACTION[rec["대사상태"]]
            results.append(rec)
            continue

        settle_qty = to_int(settle["정산수량"])
        settle_price = to_int(settle["정산단가"])
        settle_total = to_int(settle["정산합계"])
        qty_diff = settle_qty - ship_qty
        price_diff = settle_price - ship_price
        amt_diff = settle_total - ship_total

        rec.update({
            "정산수량": settle_qty, "수량차이": qty_diff,
            "정산단가": settle_price, "단가차이": price_diff,
            "정산합계": settle_total, "금액차이": amt_diff,
        })

        # (2) 단가·수량 차이
        if qty_diff != 0 or price_diff != 0:
            rec["대사상태"] = "단가·수량 차이"
            parts = []
            if qty_diff != 0:
                parts.append(f"수량 {settle_qty:,} vs 출고 {ship_qty:,} ({qty_diff:+,}개)")
            if price_diff != 0:
                parts.append(f"단가 {settle_price:,} vs 출고 {ship_price:,} ({price_diff:+,}원)")
            if qty_diff != 0 and price_diff != 0:
                rec["차이유형"] = "수량·단가 차이"
                hint = "수량과 단가가 모두 다름 — 계약 단가·반품 내역 확인 필요"
            elif qty_diff != 0:
                rec["차이유형"] = "수량 차이"
                hint = "정산서에만 차감된 수량 — 반품·누락 여부 확인 필요"
            else:
                rec["차이유형"] = "단가 차이"
                hint = "정산서에만 반영된 단가 — 할인·단가 변경 합의 여부 확인 필요"
            extra = ""
            if ar:
                extra = (f" / AR 청구 {fmt(ar_fields['총청구'])}원, 입금 {fmt(ar_fields['총입금'])}원, "
                         f"잔액 {fmt(ar_fields['잔액'])}원" + (f" (D+{ar_fields['연체일수']})" if ar_fields["연체일수"] != "" else ""))
            rec["상세사유"] = f"{', '.join(parts)} → 금액차 {amt_diff:+,}원. {hint}.{extra}"
            rec["권장조치"] = ACTION[rec["대사상태"]]
            results.append(rec)
            continue

        # (3) 끝전 차이 (수량·단가 동일, 10원 이하 차이)
        if amt_diff != 0 and abs(amt_diff) <= 10:
            rec["대사상태"] = "끝전 차이"
            rec["차이유형"] = "끝전(10원 미만 절사 추정)"
            ar_txt = f" AR 잔액 {fmt(ar_fields['잔액'])}원." if ar else ""
            rec["상세사유"] = (f"10원 미만 절사 추정 차이 {abs(amt_diff)}원 "
                          f"(출고 {fmt(ship_total)}원 → 정산 {fmt(settle_total)}원).{ar_txt} 끝전 정리로 일괄 마감 권장.")
            rec["권장조치"] = ACTION[rec["대사상태"]]
            results.append(rec)
            continue

        # 수량·단가·금액 모두 같은데 금액차가 10원 초과인 비정상 케이스
        if amt_diff != 0:
            rec["대사상태"] = "단가·수량 차이"
            rec["차이유형"] = "금액 차이(계산 확인)"
            rec["상세사유"] = f"수량·단가는 같으나 정산합계가 {amt_diff:+,}원 다름 — 정산서 계산식 확인 필요"
            rec["권장조치"] = ACTION[rec["대사상태"]]
            results.append(rec)
            continue

        # (4) AR 원장 확인
        if ar is None:
            # AR 원장이 아예 없는 경우는 별도 태그로 남긴다
            rec["대사상태"] = "AR 원장 누락"
            rec["차이유형"] = "AR 원장 미확인"
            rec["상세사유"] = "출고·정산서는 일치하나 AR 원장에서 이 품목을 찾지 못함 — AR 원장 등록 여부 확인"
            rec["권장조치"] = "AR 원장에 해당 청구 건 등록·대조 필요"
            results.append(rec)
            continue

        invoice = ar_fields["총청구"]
        collected = ar_fields["총입금"]
        balance = ar_fields["잔액"]

        if invoice != ship_total:
            # 청구금액 자체가 출고·정산서와 다른 경우
            rec["대사상태"] = "단가·수량 차이"
            rec["차이유형"] = "AR 청구금액 차이"
            rec["상세사유"] = (f"출고·정산서는 일치({fmt(ship_total)}원)하나 AR 청구금액이 {fmt(invoice)}원 "
                          f"({invoice - ship_total:+,}원)으로 다름 — AR 원장 청구 오류 확인")
            rec["권장조치"] = ACTION[rec["대사상태"]]
            results.append(rec)
            continue

        if balance == 0:
            rec["대사상태"] = "정상 일치"
            rec["차이유형"] = ""
            rec["상세사유"] = "출고·정산서·AR 입금까지 전액 일치."
        else:
            rec["대사상태"] = "부분입금·미수 잔액"
            rec["차이유형"] = "부분입금" if collected > 0 else "전액 미입금"
            overdue_txt = f", 기준일 D+{ar_fields['연체일수']}" if ar_fields["연체일수"] != "" else ""
            paid_txt = f" (최근입금 {ar_fields['최근입금일']})" if ar_fields["최근입금일"] else ""
            rec["상세사유"] = (f"출고·정산·AR 청구 일치({fmt(ship_total)}원). 입금 {fmt(collected)}원{paid_txt}, "
                          f"잔액 {fmt(balance)}원 (약정일 {ar_fields['약정일']}{overdue_txt}).")
            rec["권장조치"] = ACTION[rec["대사상태"]] + (f" (D+{ar_fields['연체일수']})" if ar_fields["연체일수"] != "" else "")
        results.append(rec)

    # ---- 정산서에만 있는 건 (출고 누락 의심) --------------------------------
    for st in settlements:
        if id(st) in used_settle:
            continue
        dealer = st["거래처"].strip()
        code = st["품목코드"].strip()
        ar_list = ar_idx.get((dealer, code), [])
        ar = ar_list[0] if ar_list else None
        if ar:
            used_ar.add(id(ar))
        results.append({
            "대사상태": "출고 누락 의심", "차이유형": "정산서만 존재",
            "출고번호": "", "정산번호": st["정산번호"].strip(), "AR번호": ar["AR번호"].strip() if ar else "",
            "거래처": dealer, "납품처": "", "품목코드": code, "품목명": st["품목명"].strip(), "출고일": "",
            "출고수량": "", "정산수량": to_int(st["정산수량"]), "수량차이": "",
            "출고단가": "", "정산단가": to_int(st["정산단가"]), "단가차이": "",
            "출고합계": "", "정산합계": to_int(st["정산합계"]), "금액차이": "",
            "AR청구금액": to_int(ar["청구금액"]) if ar else "", "AR입금금액": to_int(ar["입금금액"]) if ar else "",
            "AR잔액": to_int(ar["잔액"]) if ar else "",
            "약정결제일": ar["약정결제일"].strip() if ar else "", "연체일수": "",
            "상세사유": (f"정산서에만 존재(출고 파일·AR 원장 미확인) — 정산 {fmt(to_int(st['정산합계']))}원. "
                     f"출고 누락, 타 거래처 출고, 반품·할인 정산 여부 확인 필요."),
            "권장조치": ACTION["출고 누락 의심"],
        })

    # ---- AR 원장에만 있는 건 -------------------------------------------------
    for ar in ar_rows:
        if id(ar) in used_ar:
            continue
        balance = to_int(ar["잔액"])
        results.append({
            "대사상태": "AR 원장만 존재", "차이유형": "출고·정산서 미확인",
            "출고번호": "", "정산번호": "", "AR번호": ar["AR번호"].strip(),
            "거래처": ar["거래처"].strip(), "납품처": "", "품목코드": ar["품목코드"].strip(),
            "품목명": ar["품목명"].strip(), "출고일": "",
            "출고수량": "", "정산수량": "", "수량차이": "", "출고단가": "", "정산단가": "", "단가차이": "",
            "출고합계": "", "정산합계": "", "금액차이": "",
            "AR청구금액": to_int(ar["청구금액"]), "AR입금금액": to_int(ar["입금금액"]), "AR잔액": balance,
            "약정결제일": ar["약정결제일"].strip(), "연체일수": "",
            "상세사유": f"AR 원장에만 존재 — 청구 {fmt(to_int(ar['청구금액']))}원, 잔액 {fmt(balance)}원",
            "권장조치": ACTION["AR 원장만 존재"],
        })

    # ---- 정렬 및 저장 --------------------------------------------------------
    results.sort(key=lambda r: (STATUS_PRIORITY.get(r["대사상태"], 99), r["출고일"] or "9999", r["출고번호"] or "9999", r["거래처"]))

    out_path = OUT_DIR / "02_3way_reconcile_result.csv"
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUT_HEADER)
        for r in results:
            w.writerow([r[c] for c in OUT_HEADER])

    # ---- 요약 통계 -----------------------------------------------------------
    status_counts = Counter(r["대사상태"] for r in results)
    issue_rows = [r for r in results if r["대사상태"] != "정상 일치"]

    ship_total_all = sum(r["출고합계"] for r in results if r["출고합계"] != "")
    settle_total_all = sum(r["정산합계"] for r in results if r["정산합계"] != "")
    amt_diff_all = sum(r["금액차이"] for r in results if r["금액차이"] != "")
    ar_invoice_all = sum(r["AR청구금액"] for r in results if r["AR청구금액"] != "")
    ar_paid_all = sum(r["AR입금금액"] for r in results if r["AR입금금액"] != "")
    ar_balance_all = sum(r["AR잔액"] for r in results if r["AR잔액"] != "")
    issue_ar_balance = sum(r["AR잔액"] for r in issue_rows if r["AR잔액"] != "")

    # 상태별 집계
    by_status = {}
    for st in STATUS_ORDER + ["AR 원장 누락"]:
        rows_s = [r for r in results if r["대사상태"] == st]
        if not rows_s:
            continue
        by_status[st] = {
            "count": len(rows_s),
            "ship": sum(r["출고합계"] for r in rows_s if r["출고합계"] != ""),
            "settle": sum(r["정산합계"] for r in rows_s if r["정산합계"] != ""),
            "diff": sum(r["금액차이"] for r in rows_s if r["금액차이"] != ""),
            "ar_balance": sum(r["AR잔액"] for r in rows_s if r["AR잔액"] != ""),
        }

    lines = []
    lines.append("=" * 68)
    lines.append("샘플 2. 출고 ↔ 정산서 ↔ AR 원장 3-Way 대사 완료")
    lines.append("=" * 68)
    lines.append(f"입력: 출고 {len(shipments)}건 / 정산서 {len(settlements)}건 / AR 원장 {len(ar_rows)}건 "
                 f"(AR 기준일 {ar_base_dates[-1] if ar_base_dates else '-'})")
    lines.append(f"대사 결과: 총 {len(results)}행 (출고 기준 {len(shipments)}건 + 정산서만 존재 등 {len(results) - len(shipments)}건)")
    lines.append("")
    lines.append("[대사 상태별 건수]")
    for st, v in by_status.items():
        lines.append(f"  · {st:<12} {v['count']:>2}건   출고 {fmt(v['ship']):>12}원 / 정산 {fmt(v['settle']):>12}원 / AR잔액 {fmt(v['ar_balance']):>10}원")
    lines.append("")
    lines.append(f"[금액 합계]")
    lines.append(f"  출고합계 합계   : {fmt(ship_total_all)}원")
    lines.append(f"  정산합계 합계   : {fmt(settle_total_all)}원 (정산서만 존재 1건 포함)")
    lines.append(f"  정산-출고 차이  : {fmt(amt_diff_all)}원")
    lines.append(f"  AR 청구금액 합계: {fmt(ar_invoice_all)}원")
    lines.append(f"  AR 입금금액 합계: {fmt(ar_paid_all)}원")
    lines.append(f"  AR 미수 잔액 합계: {fmt(ar_balance_all)}원 (확인 필요 건 잔액 {fmt(issue_ar_balance)}원)")
    lines.append("")
    lines.append(f"[확인 필요 {len(issue_rows)}건]")
    for i, r in enumerate(issue_rows, start=1):
        lines.append(f"  {i:>2}. [{r['대사상태']}{('/' + r['차이유형']) if r['차이유형'] else ''}] {r['거래처']} · {r['품목명']} "
                     f"— {r['상세사유']}")
    lines.append("")
    lines.append(f"저장: {out_path}")
    report = "\n".join(lines)
    print(report)

    # ---- 요약 마크다운 -------------------------------------------------------
    md = []
    md.append("# 샘플 2. 3-Way 대사 결과 요약 (가상 데이터)\n")
    md.append(f"> 입력: `data/shipments.csv`({len(shipments)}건) · `data/settlements.csv`({len(settlements)}건) · `data/ar_ledger.csv`({len(ar_rows)}건, 기준일 {ar_base_dates[-1] if ar_base_dates else '-'})  ")
    md.append("> 출력: `output/02_3way_reconcile_result.csv`\n")
    md.append("## 핵심 수치\n")
    md.append("| 항목 | 값 |")
    md.append("| --- | ---: |")
    md.append(f"| 대사 결과 행 수 | **{len(results)}행** (출고 {len(shipments)}건 + 정산서만 존재 {len(results) - len(shipments)}건) |")
    md.append(f"| 정상 일치 | **{status_counts.get('정상 일치', 0)}건** |")
    md.append(f"| 확인 필요 | **{len(issue_rows)}건** |")
    md.append(f"| 출고합계 합계 | {fmt(ship_total_all)}원 |")
    md.append(f"| 정산합계 합계 | {fmt(settle_total_all)}원 |")
    md.append(f"| 정산-출고 차이 합계 | {fmt(amt_diff_all)}원 |")
    md.append(f"| AR 청구금액 합계 | {fmt(ar_invoice_all)}원 |")
    md.append(f"| AR 입금금액 합계 | {fmt(ar_paid_all)}원 |")
    md.append(f"| AR 미수 잔액 합계 | **{fmt(ar_balance_all)}원** |")
    md.append("")
    md.append("## 대사 상태별 집계\n")
    md.append("| 대사상태 | 건수 | 출고합계(원) | 정산합계(원) | 금액차이(원) | AR잔액(원) |")
    md.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for st, v in by_status.items():
        md.append(f"| {st} | {v['count']} | {fmt(v['ship'])} | {fmt(v['settle'])} | {fmt(v['diff'])} | {fmt(v['ar_balance'])} |")
    md.append(f"| **합계** | **{len(results)}** | **{fmt(ship_total_all)}** | **{fmt(settle_total_all)}** | **{fmt(amt_diff_all)}** | **{fmt(ar_balance_all)}** |")
    md.append("")
    md.append("## 확인 필요 건 목록\n")
    md.append("| # | 대사상태 | 차이유형 | 거래처 | 품목 | 출고번호 | 금액차이(원) | AR잔액(원) | 연체일수 | 상세사유 |")
    md.append("| ---: | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |")
    for i, r in enumerate(issue_rows, start=1):
        md.append(f"| {i} | {r['대사상태']} | {r['차이유형'] or '-'} | {r['거래처']} | {r['품목명']} | {r['출고번호'] or '-'} | "
                  f"{fmt(r['금액차이']) if r['금액차이'] != '' else '-'} | {fmt(r['AR잔액']) if r['AR잔액'] != '' else '-'} | "
                  f"{r['연체일수'] if r['연체일수'] != '' else '-'} | {r['상세사유']} |")
    md.append("")
    md.append("## 정상 일치 건\n")
    for r in results:
        if r["대사상태"] == "정상 일치":
            md.append(f"- {r['출고번호']} · {r['거래처']} · {r['품목명']} · {fmt(r['출고합계'])}원 — {r['상세사유']}")
    md.append("")
    with open(OUT_DIR / "02_3way_reconcile_summary.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))


if __name__ == "__main__":
    main()
