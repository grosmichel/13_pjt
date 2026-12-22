"""법령 파라미터(JSON) -> 엔진 Rules 필드 변환.

연장근로는 직원별 합의 여부를 따지지 않고 일괄로 막는다: 법정 기준근로시간(daily/weekly_work_limit)을
그대로 상한으로 쓴다. 합의 없이도 항상 적법한 근무표가 나오는 대신 연장근로는 배정되지 않는다.
weekly_overtime_limit, overtime_agreement_required, weekly_rest_eligibility(주휴수당 자격),
night_work_period(야간 가산)는 급여 계산용이라 근무표 제약으로 쓰지 않는다.
휴식·연속근무 등 사규 값은 여기서 다루지 않는다. 호출 측이 결과에 합쳐서 Rules 로 보낸다.
"""


from engine.rules.catalog import HARD_RULES, engine_field


def law_to_rules(law):
    """law: 법령 파라미터 dict. 반환: SolveRequest.rules 에 넣을 법령 근거 필드 dict (없는 값은 생략).
    법령 키와 엔진 필드의 대응은 rules/catalog.py 의 law_key 에서 정의한다."""
    mapping = {}
    for kind, spec in HARD_RULES.items():
        key = spec.get("law_key")
        if not key:
            continue
        if spec["engine"] == "break_tiers":
            mapping["break_tiers"] = [
                {"work_minutes": r["work_minutes"], "break_minutes": r["break_minutes"]}
                for r in law.get(key) or []
            ] or None
        else:
            mapping[engine_field(kind)[0]] = law.get(key)
    return {key: value for key, value in mapping.items() if value is not None}
