"""schemas.py 로부터 solve_request.json / solve_response.json 을 생성한다.
실행: python -m engine.api.export_schema
"""
import json
from pathlib import Path

from engine.api.schemas import SolveRequest, SolveResponse

API_DIR = Path(__file__).resolve().parent


def write_schema(model, filename):
    path = API_DIR / filename
    path.write_text(json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written: {path}")


if __name__ == "__main__":
    write_schema(SolveRequest, "solve_request.json")
    write_schema(SolveResponse, "solve_response.json")
