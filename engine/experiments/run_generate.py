"""샘플 요청을 솔버에 직접 넣고 결과를 표로 출력한다 (서버 불필요).
실행: python -m engine.experiments.run_generate [요청 JSON 경로]
"""
import json
import sys
from pathlib import Path

from engine.rules.solver import solve_generate

DEFAULT_PATH = Path(__file__).resolve().parent / "sample_generate_request.json"


def print_grid(request, result):
    dates = sorted({d["date"] for d in request["demands"]})
    cell = {(a["emp_id"], a["date"]): a["shift_code"] for a in result["assignments"]}
    print("emp_id   " + " ".join(d[5:] for d in dates) + "   분    일")
    minutes = {s["emp_id"]: s for s in result["employee_summary"]}
    for emp in request["employees"]:
        row = [f"  {cell.get((emp['emp_id'], d), '.'):<3}" for d in dates]
        summary = minutes[emp["emp_id"]]
        print(f"{emp['emp_id']:<8}" + "".join(row) + f"  {summary['worked_minutes']:>5} {summary['assigned_days']:>3}")


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    request = json.loads(path.read_text(encoding="utf-8"))
    result = solve_generate(request)
    print(f"status={result['status']} demo_only={result['demo_only']} "
          f"objective={result['objective']} time={result['solve_time_ms']}ms")
    if result["assignments"]:
        print_grid(request, result)
    for s in result["shortages"]:
        print("부족:", s)
    for c in result["conflicts"]:
        print("충돌:", c["constraint"], "-", c["message"])
    if result.get("suggestion"):
        sug = result["suggestion"]
        print(f"제안({sug['status']}): 확정 배정 {len(sug['released_assignments'])}건 해제 -> objective={sug['objective']}")
        for r in sug["released_assignments"]:
            print("  해제:", r["date"], r["emp_id"], r["shift_code"])
