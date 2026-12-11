"""CLI: 입력 JSON → 공통 결과 JSON.

python run.py examples/sample_instance.json --mode GENERATE --solver cpsat
python run.py examples/sample_instance.json --solver greedy
python run.py examples/sample_instance.json --solver cpsat --alternatives 2
"""
import argparse
import json
from pathlib import Path

from engine import Instance, solve_exhaustive, solve_greedy
from engine.result import MODE_ORDER


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--mode", default="GENERATE", choices=list(MODE_ORDER))
    ap.add_argument("--solver", default="cpsat", choices=["cpsat", "greedy", "exhaustive"])
    ap.add_argument("--alternatives", type=int, default=0)
    ap.add_argument("--out")
    args = ap.parse_args()

    inst = Instance.from_dict(json.loads(Path(args.input).read_text(encoding="utf-8")))
    if args.solver == "cpsat":
        from engine.cpsat_engine import find_alternatives, solve
        res = solve(inst, args.mode)
        if args.alternatives:
            res["alternatives"] = find_alternatives(inst, args.mode, res, k=args.alternatives)
    elif args.solver == "greedy":
        res = solve_greedy(inst, args.mode)
    else:
        res = solve_exhaustive(inst, args.mode)
    text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
