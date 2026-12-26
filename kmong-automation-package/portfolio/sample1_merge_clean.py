#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
샘플 1. 제각각인 거래처 매출 CSV 2개 병합·정리
================================================================
입력 (data/ 폴더)
  - vendor_a_sales.csv  (컬럼: 거래일자, 거래처명, 품목코드, 품목명, 수량, 단가, 금액, 비고)
  - vendor_b_sales.csv  (컬럼: 일자, 고객사, 제품코드, 제품명, 판매수량, 판매단가, 합계(원), 메모 / CP949)

하는 일
  1) 인코딩 자동 감지 (UTF-8 BOM / CP949) 후 읽기
  2) 서로 다른 컬럼명을 공통 컬럼으로 통일
  3) 제각각인 날짜 표기(2026-11-03, 2026/11/04, 2026.11.05, 20261106, 2026년 11월 5일)를
     YYYY-MM-DD 로 정규화
  4) 금액·단가의 쉼표/원 표기 제거 후 숫자 변환, 금액 = 수량 × 단가 검증
  5) 중복 행 제거 (완전 동일 + 날짜·금액 표기만 달라 정규화 후 같아진 중복까지)
  6) 거래일자·거래처명·품목코드 순으로 정렬해 CSV 저장

출력 (output/ 폴더)
  - 01_merged_clean_sales.csv
  - 01_merge_summary.md
"""
import csv
import re
from collections import Counter
from datetime import date
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
OUT_DIR = BASE_DIR / "output"

# 파일별 컬럼 매핑 (왼쪽: 원본 컬럼명, 오른쪽: 공통 필드명)
SCHEMAS = {
    "vendor_a_sales.csv": {
        "거래일자": "date", "거래처명": "customer", "품목코드": "code", "품목명": "item",
        "수량": "qty", "단가": "price", "금액": "amount", "비고": "memo",
    },
    "vendor_b_sales.csv": {
        "일자": "date", "고객사": "customer", "제품코드": "code", "제품명": "item",
        "판매수량": "qty", "판매단가": "price", "합계(원)": "amount", "메모": "memo",
    },
}
REQUIRED_FIELDS = ["date", "customer", "code", "item", "qty", "price", "amount", "memo"]

OUT_HEADER = ["거래일자", "거래처명", "품목코드", "품목명", "수량", "단가", "금액", "출처파일"]


def read_csv_auto(path: Path):
    """UTF-8(BOM 포함)을 먼저 시도하고, 실패하면 CP949(한국 엑셀 기본)로 읽는다."""
    for enc in ("utf-8-sig", "cp949"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                reader = csv.DictReader(f)
                rows = list(reader)
                return reader.fieldnames, rows, enc
        except UnicodeDecodeError:
            continue
    raise ValueError(f"인코딩을 확인할 수 없습니다: {path.name}")


def parse_date(text: str) -> str:
    """여러 날짜 표기를 YYYY-MM-DD 로 통일한다."""
    s = (text or "").strip()
    # 2026년 11월 5일 / 2026-11-03 / 2026/11/04 / 2026.11.05
    m = re.match(r"^(\d{4})\s*(?:년|[./-])\s*(\d{1,2})\s*(?:월|[./-])\s*(\d{1,2})\s*일?$", s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        return date(y, mo, d).isoformat()
    # 20261106
    m = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        return date(y, mo, d).isoformat()
    raise ValueError(f"날짜 형식을 해석할 수 없습니다: {text!r}")


def to_int(text) -> int:
    """'1,120,000원' -> 1120000, '2,750' -> 2750"""
    s = str(text).strip().replace(",", "").replace("원", "").replace(" ", "")
    if s in ("", "-"):
        return 0
    return int(float(s))


def date_style(text: str) -> str:
    """요약용: 원본 날짜 표기 스타일 이름"""
    s = (text or "").strip()
    if "년" in s:
        return "YYYY년 M월 D일"
    if re.match(r"^\d{8}$", s):
        return "YYYYMMDD"
    if "-" in s:
        return "YYYY-MM-DD"
    if "/" in s:
        return "YYYY/MM/DD"
    if "." in s:
        return "YYYY.MM.DD"
    return "기타"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    merged = []
    seen_keys = {}            # 정규화 키 -> 최초 출처
    seen_raw = set()          # 원본 그대로(공백 정리 후) 동일한 행인지 판별
    stats = {
        "files": {},
        "raw_total": 0,
        "dup_exact": 0,
        "dup_normalized": 0,
        "date_styles": Counter(),
        "amount_mismatch": 0,
        "amount_mismatches": [],
    }

    for filename, mapping in SCHEMAS.items():
        path = DATA_DIR / filename
        if not path.exists():
            raise FileNotFoundError(f"입력 파일이 없습니다: {path} (먼저 make_dummy_data.py를 실행하세요)")
        fieldnames, rows, enc = read_csv_auto(path)
        missing = [col for col in mapping if col not in fieldnames]
        if missing:
            raise ValueError(f"{filename}에 필요한 컬럼이 없습니다: {missing}")

        kept = 0
        exact_dups = 0
        norm_dups = 0
        date_col = next(col for col, field in mapping.items() if field == "date")
        for row in rows:
            stats["raw_total"] += 1
            stats["date_styles"][date_style(row[date_col])] += 1

            rec = {field: (row[col] or "").strip() for col, field in mapping.items()}
            rec["date"] = parse_date(rec["date"])
            rec["qty"] = to_int(rec["qty"])
            rec["price"] = to_int(rec["price"])
            rec["amount"] = to_int(rec["amount"])

            # 금액 = 수량 × 단가 검증
            expected = rec["qty"] * rec["price"]
            if rec["amount"] != expected:
                stats["amount_mismatch"] += 1
                stats["amount_mismatches"].append(f"{filename} {rec['date']} {rec['customer']} {rec['item']}: 입력 {rec['amount']:,} / 계산 {expected:,}")

            raw_sig = tuple((row[col] or "").strip() for col in mapping)
            key = (rec["date"], rec["customer"], rec["code"], rec["item"], rec["qty"], rec["price"])

            if key in seen_keys:
                if raw_sig in seen_raw:
                    exact_dups += 1
                    stats["dup_exact"] += 1
                else:
                    norm_dups += 1
                    stats["dup_normalized"] += 1
                continue

            seen_keys[key] = filename
            seen_raw.add(raw_sig)
            rec["source"] = filename
            merged.append(rec)
            kept += 1

        stats["files"][filename] = {"encoding": enc, "raw": len(rows), "kept": kept,
                                    "dup_exact": exact_dups, "dup_normalized": norm_dups}

    merged.sort(key=lambda r: (r["date"], r["customer"], r["code"], r["item"]))

    out_path = OUT_DIR / "01_merged_clean_sales.csv"
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUT_HEADER)
        for r in merged:
            w.writerow([r["date"], r["customer"], r["code"], r["item"], r["qty"], r["price"], r["amount"], r["source"]])

    total_amount = sum(r["amount"] for r in merged)
    total_qty = sum(r["qty"] for r in merged)
    customers = sorted({r["customer"] for r in merged})
    by_source = Counter(r["source"] for r in merged)
    dup_total = stats["dup_exact"] + stats["dup_normalized"]

    # 콘솔 요약
    lines = []
    lines.append("=" * 60)
    lines.append("샘플 1. 거래처 매출 CSV 2개 병합·정리 완료")
    lines.append("=" * 60)
    for fn, s in stats["files"].items():
        lines.append(f"[입력] {fn} ({s['encoding']}) : 원본 {s['raw']}행 → 정리 후 {s['kept']}행 "
                     f"(완전 중복 {s['dup_exact']}, 표기 차이 정규화 중복 {s['dup_normalized']} 제거)")
    lines.append(f"원본 합계 {stats['raw_total']}행 → 중복 {dup_total}행 제거 → 최종 {len(merged)}행")
    lines.append(f"  · 완전 동일 중복        : {stats['dup_exact']}행")
    lines.append(f"  · 표기 차이 정규화 중복 : {stats['dup_normalized']}행")
    lines.append(f"원본 날짜 표기: " + ", ".join(f"{k} {v}행" for k, v in stats["date_styles"].items()) + " → 모두 YYYY-MM-DD로 통일")
    lines.append(f"금액 = 수량 × 단가 검증: {len(merged) - stats['amount_mismatch']}/{len(merged)}건 일치"
                 + ("" if stats["amount_mismatch"] == 0 else f" / 불일치 {stats['amount_mismatch']}건"))
    lines.append(f"최종 거래처 {len(customers)}곳, 수량 합계 {total_qty:,}, 매출 합계 {total_amount:,}원")
    for src, cnt in by_source.items():
        lines.append(f"  · {src}: {cnt}건")
    lines.append(f"저장: {out_path}")
    report = "\n".join(lines)
    print(report)

    # 요약 마크다운 저장
    md = []
    md.append("# 샘플 1. 거래처 매출 CSV 병합·정리 요약 (가상 데이터)\n")
    md.append("> 입력: `data/vendor_a_sales.csv`(UTF-8) + `data/vendor_b_sales.csv`(CP949) → 출력: `output/01_merged_clean_sales.csv`\n")
    md.append("## 처리 결과 한눈에 보기\n")
    md.append("| 구분 | 값 |")
    md.append("| --- | --- |")
    md.append(f"| 원본 행 수 | {stats['raw_total']}행 (A {stats['files']['vendor_a_sales.csv']['raw']} + B {stats['files']['vendor_b_sales.csv']['raw']}) |")
    md.append(f"| 제거한 중복 행 | {dup_total}행 (완전 동일 {stats['dup_exact']} + 표기 차이 정규화 중복 {stats['dup_normalized']}) |")
    md.append(f"| 최종 정리 행 | **{len(merged)}행** (A {by_source.get('vendor_a_sales.csv', 0)} + B {by_source.get('vendor_b_sales.csv', 0)}) |")
    md.append(f"| 금액 검증 (금액=수량×단가) | {len(merged) - stats['amount_mismatch']}/{len(merged)}건 일치 |")
    md.append(f"| 거래처 수 | {len(customers)}곳 |")
    md.append(f"| 수량 합계 | {total_qty:,} |")
    md.append(f"| 매출 합계 | **{total_amount:,}원** |")
    md.append("")
    md.append("## 파일별 처리 내역\n")
    md.append("| 파일 | 인코딩 | 원본 | 최종 | 완전 중복 제거 | 정규화 중복 제거 |")
    md.append("| --- | --- | --- | --- | --- | --- |")
    for fn, s in stats["files"].items():
        md.append(f"| `{fn}` | {s['encoding']} | {s['raw']}행 | {s['kept']}행 | {s['dup_exact']}행 | {s['dup_normalized']}행 |")
    md.append("")
    md.append("## 날짜 표기 정규화\n")
    md.append("원본에서 발견된 날짜 표기: " + ", ".join(f"`{k}` {v}행" for k, v in stats["date_styles"].items()) + "  ")
    md.append("→ 모두 `YYYY-MM-DD` 형식으로 통일했습니다.\n")
    md.append("## 거래처별 매출 (정리 후)\n")
    md.append("| 거래처 | 건수 | 매출 합계(원) |")
    md.append("| --- | ---: | ---: |")
    for cust in customers:
        rows_c = [r for r in merged if r["customer"] == cust]
        md.append(f"| {cust} | {len(rows_c)} | {sum(r['amount'] for r in rows_c):,} |")
    md.append(f"| **합계** | **{len(merged)}** | **{total_amount:,}** |")
    md.append("")
    if stats["amount_mismatches"]:
        md.append("## 금액 불일치 행\n")
        for m in stats["amount_mismatches"]:
            md.append(f"- {m}")
        md.append("")
    else:
        md.append("## 데이터 품질 메모\n")
        md.append("- 금액이 `수량 × 단가`와 다른 행은 없었습니다.\n")
    with open(OUT_DIR / "01_merge_summary.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md))


if __name__ == "__main__":
    main()
