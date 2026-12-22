"""Stateless 연산 엔진. 실행: uvicorn engine.api.main:app --port 8001"""
from fastapi import FastAPI, HTTPException

from engine.api.schemas import ReviewRequest, ReviewResponse, SolveRequest, SolveResponse
from engine.review.facts import failure_facts, schedule_facts
from engine.review.gms import ReviewUnavailable, review
from engine.rules.solver import SolveInputError, solve_generate, validate_request

app = FastAPI(title="Shift Solver Engine")


@app.post("/internal/v1/solve", response_model=SolveResponse)
def solve(request: SolveRequest):
    if request.mode != "GENERATE":
        raise HTTPException(status_code=501, detail=f"{request.mode} 모드는 아직 구현되지 않았습니다.")
    try:
        return solve_generate(request.model_dump(mode="json"))
    except SolveInputError as exc:
        raise HTTPException(status_code=422, detail=exc.args[0])



@app.post("/internal/v1/review", response_model=ReviewResponse)
def review_schedule(body: ReviewRequest):
    request = body.request.model_dump(mode="json")
    try:
        validate_request(request)
    except SolveInputError as exc:
        raise HTTPException(status_code=422, detail=exc.args[0])
    codes = {s["code"] for s in request["shifts"]}
    emp_ids = {e["emp_id"] for e in request["employees"]}
    assignments = [a.model_dump(mode="json") for a in body.assignments]
    if any(a["shift_code"] not in codes or a["emp_id"] not in emp_ids for a in assignments):
        raise HTTPException(status_code=422, detail="배정이 없는 직원·근무 코드를 가리킵니다.")
    try:
        facts = schedule_facts(request, assignments)
        if body.context:
            facts["failure"] = failure_facts(request, body.context.model_dump(mode="json"))
        return review(facts)
    except ReviewUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc))
