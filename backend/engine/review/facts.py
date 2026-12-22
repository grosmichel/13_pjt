"""근무표에서 검토에 쓸 사실을 결정적으로 계산한다. LLM 에는 이 사실만 보내고, 규칙 판정은 여기서 끝낸다.
직원은 emp_id 만 쓴다 (이름 등 개인정보는 엔진 입력에 없다)."""
from datetime import date, timedelta

from engine.rules.solver import DEFAULT_RULES

DAY = 24 * 60


def label(emp_id):
    return f"EMP{emp_id}"


def effective_rules(request):
    rules = dict(DEFAULT_RULES)
    rules.update({k: v for k, v in (request.get("rules") or {}).items() if k in DEFAULT_RULES and v is not None})
    return rules


def longest_run(days):
    best = run = 0
    previous = None
    for day in sorted(days):
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        best, previous = max(best, run), day
    return best


def schedule_facts(request, assignments):
    """assignments: [{date, emp_id, shift_code}] -> 검토용 사실과 규칙 판정."""
    rules = effective_rules(request)
    shifts = {s["code"]: s for s in request["shifts"]}
    worked = {c: s["end_minute"] - s["start_minute"] - s["break_minutes"] for c, s in shifts.items()}
    start = date.fromisoformat(str(request["horizon"]["start_date"]))
    end = date.fromisoformat(str(request["horizon"]["end_date"]))
    horizon_days = (end - start).days + 1
    availability = {(a["emp_id"], str(a["date"])): a for a in request.get("availability", [])}
    demands = {(str(d["date"]), d["shift_code"]): d for d in request.get("demands", [])}
    employees = {e["emp_id"]: e for e in request["employees"]}

    by_emp = {e: [] for e in employees}
    slot_count = {}
    for a in assignments:
        day = date.fromisoformat(str(a["date"]))
        s = shifts[a["shift_code"]]
        base = (day - start).days * DAY
        by_emp.setdefault(a["emp_id"], []).append((day, base + s["start_minute"], base + s["end_minute"], a["shift_code"]))
        key = (str(a["date"]), a["shift_code"])
        slot_count[key] = slot_count.get(key, 0) + 1

    people, worst = [], {"rest": None, "run": 0, "week": 0, "week_days": 0, "day": 0, "per_day": 1}
    for emp_id, rows in by_emp.items():
        rows.sort(key=lambda r: r[1])
        days = [r[0] for r in rows]
        gaps = [b[1] - a[2] for a, b in zip(rows, rows[1:])]
        weeks = {}
        for day, _, _, code in rows:
            week = weeks.setdefault(day.isocalendar()[:2], [0, 0])
            week[0] += worked[code]
            week[1] += 1
        violations = 0
        for day, _, _, code in rows:
            av = availability.get((emp_id, day.isoformat()), {})
            preferred = av.get("preferred_shift_codes") or []
            if (preferred and code not in preferred) or code in (av.get("avoided_shift_codes") or []) or av.get("prefer_off"):
                violations += 1
        rest_weekday = employees.get(emp_id, {}).get("rest_weekday")
        person = {
            "id": label(emp_id),
            "role": employees.get(emp_id, {}).get("role", "STAFF"),
            "worked_minutes": sum(worked[r[3]] for r in rows),
            "days": len(set(days)),
            "night_shifts": sum(1 for r in rows if shifts[r[3]]["end_minute"] > DAY),
            "max_consecutive_days": longest_run(set(days)),
            "min_rest_minutes": min(gaps) if gaps else None,
            "max_week_minutes": max((w[0] for w in weeks.values()), default=0),
            "preference_violations": violations,
            "worked_on_rest_weekday": sum(1 for d in days if rest_weekday is not None and d.weekday() == rest_weekday),
            "shifts": {code: sum(1 for r in rows if r[3] == code) for code in sorted({r[3] for r in rows})},
        }
        people.append(person)
        if gaps:
            worst["rest"] = min(gaps) if worst["rest"] is None else min(worst["rest"], min(gaps))
        worst["run"] = max(worst["run"], person["max_consecutive_days"])
        worst["week"] = max(worst["week"], person["max_week_minutes"])
        worst["week_days"] = max([worst["week_days"]] + [w[1] for w in weeks.values()])
        worst["day"] = max([worst["day"]] + [worked[r[3]] for r in rows])
        worst["per_day"] = max([worst["per_day"]] + [days.count(d) for d in set(days)])
        worst.setdefault("rest_weekday", 0)
        worst["rest_weekday"] += person["worked_on_rest_weekday"]

    slots = []
    for key, d in sorted(demands.items()):
        assigned = slot_count.get(key, 0)
        slots.append({"date": key[0], "shift": key[1], "assigned": assigned,
                      "minimum": d["required_count"], "recommended": d.get("target_count") or d["required_count"]})

    checks = [
        {"rule": "하루 1근무", "limit": 1, "actual": worst["per_day"], "ok": worst["per_day"] <= 1},
        {"rule": "최소 인원", "limit": None, "actual": sum(1 for s in slots if s["assigned"] < s["minimum"]),
         "ok": all(s["assigned"] >= s["minimum"] for s in slots)},
        {"rule": "지정 휴무 요일 근무", "limit": 0, "actual": worst.get("rest_weekday", 0),
         "ok": worst.get("rest_weekday", 0) == 0},
    ]
    if rules["min_rest_minutes"]:
        checks.append({"rule": "근무 간 최소 휴식(분)", "limit": rules["min_rest_minutes"], "actual": worst["rest"],
                       "ok": worst["rest"] is None or worst["rest"] >= rules["min_rest_minutes"]})
    if rules["max_consecutive_days"]:
        checks.append({"rule": "최대 연속 근무일", "limit": rules["max_consecutive_days"], "actual": worst["run"],
                       "ok": worst["run"] <= rules["max_consecutive_days"]})
    if rules["max_daily_minutes"]:
        checks.append({"rule": "1일 최대 실근로(분)", "limit": rules["max_daily_minutes"], "actual": worst["day"],
                       "ok": worst["day"] <= rules["max_daily_minutes"]})
    if rules["max_weekly_minutes"]:
        checks.append({"rule": "주 최대 실근로(분)", "limit": rules["max_weekly_minutes"], "actual": worst["week"],
                       "ok": worst["week"] <= rules["max_weekly_minutes"]})
    if rules["weekly_rest_min_days"]:
        limit = 7 - rules["weekly_rest_min_days"]
        checks.append({"rule": "주 최대 근무일(주휴)", "limit": limit, "actual": worst["week_days"],
                       "ok": worst["week_days"] <= limit})

    minutes = [p["worked_minutes"] for p in people]
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat(), "days": horizon_days},
        "rules": rules,
        "checks": checks,
        "fairness": {"max_minus_min_worked_minutes": (max(minutes) - min(minutes)) if minutes else 0,
                     "idle_employees": sum(1 for p in people if p["days"] == 0)},
        "recommended_fill": {"assigned": sum(min(s["assigned"], s["recommended"]) for s in slots),
                             "recommended": sum(s["recommended"] for s in slots)},
        "slots_below_recommended": [s for s in slots if s["assigned"] < s["recommended"]],
        "employees": people,
    }


def failure_facts(request, context):
    """생성 실패 근무표: 원인과 해결안. 휴가 조정 요청이 후보(조정 가능한 휴가) 중 몇 건인지 함께 준다."""
    pool = {}
    for leave in request.get("adjustable_leave", []):
        pool.setdefault(str(leave["date"]), []).append(label(leave["emp_id"]))
    asked = {}
    for a in context["leave_adjustments"]:
        asked.setdefault(str(a["date"]), []).append({"employee": label(a["emp_id"]), "shift": a["shift_code"]})
    return {
        "note": ("원래 조건으로는 근무표를 만들 수 없었고, 부족은 아직 그대로 남아 있다. 아래 해결안은 대상 직원의 동의 전 제안이다. "
                 "employees·checks 는 해결안을 적용한다고 가정한 근무표 기준이다."),
        "applied": False,
        "conflicts": context["conflicts"],
        "leave_adjustment_requests": [
            {"date": day, "requests": rows, "adjustable_leave_on_day": len(pool.get(day, []))}
            for day, rows in sorted(asked.items())
        ],
        "released_assignments": [
            {"date": str(a["date"]), "employee": label(a["emp_id"]), "shift": a["shift_code"]}
            for a in context["released_assignments"]
        ],
        "remaining_shortage_after_fix": context["remaining_shortage"],
    }
