"""Stateless 연산 엔진. 실행: uvicorn engine.api.main:app --port 8001"""
from fastapi import FastAPI, HTTPException

from engine.api.schemas import SolveRequest, SolveResponse
from engine.rules.solver import SolveInputError, solve_generate

app = FastAPI(title="Shift Solver Engine")


@app.post("/internal/v1/solve", response_model=SolveResponse)
def solve(request: SolveRequest):
    if request.mode != "GENERATE":
        raise HTTPException(status_code=501, detail=f"{request.mode} 모드는 아직 구현되지 않았습니다.")
    try:
        return solve_generate(request.model_dump(mode="json"))
    except SolveInputError as exc:
        raise HTTPException(status_code=422, detail=exc.args[0])

