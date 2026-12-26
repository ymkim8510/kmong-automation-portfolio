#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
전체 샘플 실행 스크립트 (편의용)
  1) make_dummy_data.py        가상 데이터 생성 (data/)
  2) sample1_merge_clean.py    거래처 매출 CSV 2개 병합·정리
  3) sample2_3way_reconcile.py 출고 ↔ 정산서 ↔ AR 원장 3-Way 대사
  4) sample3_monthly_report.py 월말 마감 요약 리포트

실행:  python3 run_all.py
"""
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SCRIPTS = [
    "make_dummy_data.py",
    "sample1_merge_clean.py",
    "sample2_3way_reconcile.py",
    "sample3_monthly_report.py",
]


def main():
    for script in SCRIPTS:
        print("\n" + "#" * 68)
        print(f"# 실행: {script}")
        print("#" * 68, flush=True)
        result = subprocess.run([sys.executable, str(BASE_DIR / script)], cwd=str(BASE_DIR))
        sys.stdout.flush()
        if result.returncode != 0:
            raise SystemExit(f"{script} 실행 실패 (exit code {result.returncode})")
    print("\n모든 샘플이 오류 없이 실행되었습니다. output/ 폴더를 확인하세요.")


if __name__ == "__main__":
    main()
