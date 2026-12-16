"""입력 모델, JSON 직렬화, 입력 검증, 공통 전처리(주 단위·휴게 구간·변경 가중치).

명세 기준
- x[e,d,s] ∈ {0,1}, h[s]는 휴게 제외 정수 근로분
- 주는 월요일 기준 (week key = 해당 주 월요일 ISO 날짜)
- 미성년·특례·연장근로·자정 통과 교대는 MVP 미지원 → 입력 검증에서 MODEL_INVALID
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from datetime import date

LEGAL_WEEKLY_CAP = 2400   # 주 40시간
LEGAL_DAILY_CAP = 480     # 일 8시간
MODES = ("GENERATE", "LEAVE_CHECK", "REPAIR", "GENERATE_ROBUST")


def hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def week_of(d: str) -> str:
    """월요일 기준 주 키."""
    dt = date.fromisoformat(d)
    return date.fromordinal(dt.toordinal() - dt.weekday()).isoformat()


@dataclass(frozen=True)
class Shift:
    id: str
    start: str
    end: str
    break_start: str | None = None
    break_end: str | None = None

    @property
    def start_min(self) -> int:
        return hhmm(self.start)

    @property
    def end_min(self) -> int:
        return hhmm(self.end)

    @property
    def break_minutes(self) -> int:
        if self.break_start is None:
            return 0
        return hhmm(self.break_end) - hhmm(self.break_start)

    @property
    def work_minutes(self) -> int:
        """h[s]: 휴게 제외 근로분."""
        return self.end_min - self.start_min - self.break_minutes

    def is_working_at(self, minute: int) -> bool:
        """해당 분에 실근로 중인지(휴게 중이면 False)."""
        if not (self.start_min <= minute < self.end_min):
            return False
        if self.break_start is not None and hhmm(self.break_start) <= minute < hhmm(self.break_end):
            return False
        return True


@dataclass
class Employee:
    id: str
    qualifications: list[str] = field(default_factory=list)
    weekly_cap_minutes: int = LEGAL_WEEKLY_CAP     # 개인 상한
    contract_weekly_minutes: int = 0               # 공평성 기준 B 기본값 (법적 상한 아님)


@dataclass
class CoverageRequirement:
    """동시간 실근로 최소 인원(휴게 시간대 포함 검증)."""
    date: str
    start: str
    end: str
    min_count: int
    qualification: str | None = None

    @property
    def key(self) -> str:
        q = f":{self.qualification}" if self.qualification else ""
        return f"{self.date} {self.start}-{self.end}{q}"


@dataclass
class Policy:
    """담당자 입력/검토 항목. 미확인 시 확정 차단."""
    weekly_holiday_confirmed: bool = False      # 주휴일 적용·지정 휴일
    contract_minimum_verified: bool = False     # 계약상 최소 보장시간·소정근로 충족
    exclusive_roles_required: bool = False      # 한 사람이 두 역할 동시 충족 불가한 직무 (MVP 미지원)


@dataclass
class Params:
    seed: int = 0
    time_limit_ms: int = 10_000     # 전체 솔버 목표 시간(단계 공유)
    gamma: int = 1                  # 강건성 Γ
    num_workers: int = 8


@dataclass
class Instance:
    employees: list[Employee]
    dates: list[str]
    shifts: list[Shift]
    min_staff: dict[tuple[str, str], int]                 # m[d,s]
    target_staff: dict[tuple[str, str], int]              # t[d,s]
    qual_min: dict[tuple[str, str, str], int] = field(default_factory=dict)   # m[d,s,k]
    coverage: list[CoverageRequirement] = field(default_factory=list)
    unavailable: set[tuple[str, str]] = field(default_factory=set)            # 확정 휴가·결근·불가
    fixed: dict[tuple[str, str], str | None] = field(default_factory=dict)    # 완료/진행 근무 (None=휴무 고정)
    existing_minutes: dict[tuple[str, str], int] = field(default_factory=dict)  # (e,week) 계획 기간 밖 실제·확정 근로분
    fairness_base: dict[tuple[str, str], int] = field(default_factory=dict)     # (e,week) B 재정의
    want_off: dict[tuple[str, str], int] = field(default_factory=dict)          # 희망 휴무 가중치 1~5
    want_shift: dict[tuple[str, str, str], int] = field(default_factory=dict)   # 희망 근무 가중치 1~5
    baseline: dict[tuple[str, str], str | None] | None = None                   # x⁰ (None=기준 없음)
    change_burden: dict[tuple[str, str], int] = field(default_factory=dict)     # 선호 변경 부담 0~5
    today: str | None = None
    policy: Policy = field(default_factory=Policy)
    params: Params = field(default_factory=Params)

    # ---------- 파생 정보 ----------
    @property
    def employee_ids(self) -> list[str]:
        return [e.id for e in self.employees]

    @property
    def shift_ids(self) -> list[str]:
        return [s.id for s in self.shifts]

    def emp(self, eid: str) -> Employee:
        return next(e for e in self.employees if e.id == eid)

    def shift(self, sid: str) -> Shift:
        return next(s for s in self.shifts if s.id == sid)

    @property
    def weeks(self) -> list[str]:
        return sorted({week_of(d) for d in self.dates})

    def dates_in_week(self, w: str) -> list[str]:
        return [d for d in self.dates if week_of(d) == w]

    def weekly_limit(self, eid: str) -> int:
        return min(LEGAL_WEEKLY_CAP, self.emp(eid).weekly_cap_minutes)

    def fairness_B(self, eid: str, w: str) -> int:
        return self.fairness_base.get((eid, w), self.emp(eid).contract_weekly_minutes)

    def change_weight(self, eid: str, d: str) -> int:
        """a = 1 + round(9·exp(−0.3·남은 일수)) + 선호 변경 부담. 솔버 밖에서 정수화."""
        remaining = 0
        if self.today is not None:
            remaining = max(0, (date.fromisoformat(d) - date.fromisoformat(self.today)).days)
        return 1 + math.floor(9 * math.exp(-0.3 * remaining) + 0.5) + self.change_burden.get((eid, d), 0)

    # ---------- 직렬화 ----------
    def to_dict(self) -> dict:
        def recs(dct, keys, valname):
            return [dict(zip(keys, k)) | {valname: v} for k, v in sorted(dct.items(), key=lambda kv: str(kv[0]))]

        return {
            "employees": [vars(e) | {"qualifications": list(e.qualifications)} for e in self.employees],
            "dates": list(self.dates),
            "shifts": [vars(s).copy() for s in self.shifts],
            "staffing": [
                {"date": d, "shift": s, "min": self.min_staff.get((d, s), 0), "target": self.target_staff.get((d, s), 0)}
                for d in self.dates for s in self.shift_ids
            ],
            "qual_min": recs(self.qual_min, ("date", "shift", "qualification"), "min"),
            "coverage": [vars(c).copy() for c in self.coverage],
            "unavailable": [{"employee": e, "date": d} for e, d in sorted(self.unavailable)],
            "fixed": recs(self.fixed, ("employee", "date"), "shift"),
            "existing_minutes": recs(self.existing_minutes, ("employee", "week"), "minutes"),
            "fairness_base": recs(self.fairness_base, ("employee", "week"), "minutes"),
            "want_off": recs(self.want_off, ("employee", "date"), "weight"),
            "want_shift": recs(self.want_shift, ("employee", "date", "shift"), "weight"),
            "baseline": None if self.baseline is None else recs(
                {k: v for k, v in self.baseline.items() if v is not None}, ("employee", "date"), "shift"),
            "change_burden": recs(self.change_burden, ("employee", "date"), "burden"),
            "today": self.today,
            "policy": vars(self.policy).copy(),
            "params": vars(self.params).copy(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Instance":
        def tdict(items, keys, val):
            return {tuple(r[k] for k in keys): r[val] for r in items or []}

        employees = [Employee(**e) for e in d["employees"]]
        dates = list(d["dates"])
        baseline = None
        if d.get("baseline") is not None:
            baseline = {(e.id, dt): None for e in employees for dt in dates}
            baseline.update(tdict(d["baseline"], ("employee", "date"), "shift"))
        st = d.get("staffing", [])
        return cls(
            employees=employees,
            dates=dates,
            shifts=[Shift(**s) for s in d["shifts"]],
            min_staff={(r["date"], r["shift"]): r.get("min", 0) for r in st},
            target_staff={(r["date"], r["shift"]): r.get("target", r.get("min", 0)) for r in st},
            qual_min=tdict(d.get("qual_min"), ("date", "shift", "qualification"), "min"),
            coverage=[CoverageRequirement(**c) for c in d.get("coverage", [])],
            unavailable={(r["employee"], r["date"]) for r in d.get("unavailable", [])},
            fixed=tdict(d.get("fixed"), ("employee", "date"), "shift"),
            existing_minutes=tdict(d.get("existing_minutes"), ("employee", "week"), "minutes"),
            fairness_base=tdict(d.get("fairness_base"), ("employee", "week"), "minutes"),
            want_off=tdict(d.get("want_off"), ("employee", "date"), "weight"),
            want_shift=tdict(d.get("want_shift"), ("employee", "date", "shift"), "weight"),
            baseline=baseline,
            change_burden=tdict(d.get("change_burden"), ("employee", "date"), "burden"),
            today=d.get("today"),
            policy=Policy(**d.get("policy", {})),
            params=Params(**d.get("params", {})),
        )

    def revision(self) -> str:
        """input_revision: 정규화한 입력의 해시."""
        raw = json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


# ---------- 입력 검증 (MODEL_INVALID 판정) ----------
def required_break(work_minutes: int) -> int:
    if work_minutes >= 480:
        return 60
    if work_minutes >= 240:
        return 30
    return 0


def validate_instance(inst: Instance) -> list[str]:
    errs: list[str] = []
    E, D, S = set(inst.employee_ids), set(inst.dates), set(inst.shift_ids)
    if len(E) != len(inst.employees):
        errs.append("직원 id 중복")
    if len(D) != len(inst.dates):
        errs.append("날짜 중복")
    for d in inst.dates:
        try:
            date.fromisoformat(d)
        except ValueError:
            errs.append(f"날짜 형식 오류: {d}")
    for s in inst.shifts:
        if s.end_min <= s.start_min:
            errs.append(f"교대 {s.id}: 자정 통과 교대는 MVP 미지원")
            continue
        if (s.break_start is None) != (s.break_end is None):
            errs.append(f"교대 {s.id}: 휴게 시작/종료 중 하나만 입력됨")
            continue
        if s.break_start is not None:
            bs, be = hhmm(s.break_start), hhmm(s.break_end)
            if not (s.start_min < bs < be < s.end_min):
                errs.append(f"교대 {s.id}: 휴게는 근무 도중(시작·종료 시각 사이)에 있어야 함")
        if s.work_minutes > LEGAL_DAILY_CAP:
            errs.append(f"교대 {s.id}: 근로분 {s.work_minutes} > 일 {LEGAL_DAILY_CAP}분 (연장근로 MVP 미지원)")
        if s.break_minutes < required_break(s.work_minutes):
            errs.append(f"교대 {s.id}: 근로 {s.work_minutes}분에 휴게 {s.break_minutes}분 < 법정 {required_break(s.work_minutes)}분")
    for (d, s), m in inst.min_staff.items():
        t = inst.target_staff.get((d, s), m)
        if d not in D or s not in S:
            errs.append(f"인원 요구 참조 오류: {d},{s}")
        if not (0 <= m <= t):
            errs.append(f"{d} {s}: 0 ≤ 최소 {m} ≤ 목표 {t} 위반")
    for (d, s, k), m in inst.qual_min.items():
        if d not in D or s not in S or m < 0:
            errs.append(f"자격 최소 인원 오류: {d},{s},{k}")
    for c in inst.coverage:
        if c.date not in D or hhmm(c.end) <= hhmm(c.start) or c.min_count < 0:
            errs.append(f"동시간 인원 요구 오류: {c.key}")
    for (e, d), s in inst.fixed.items():
        if e not in E or d not in D or (s is not None and s not in S):
            errs.append(f"고정 배정 참조 오류: {e},{d},{s}")
    for (e, d) in inst.unavailable:
        if e not in E or d not in D:
            errs.append(f"불가 일정 참조 오류: {e},{d}")
    for (e, d), w in inst.want_off.items():
        if not (1 <= w <= 5) or e not in E or d not in D:
            errs.append(f"희망 휴무 오류(가중치 1~5): {e},{d},{w}")
    for (e, d, s), w in inst.want_shift.items():
        if not (1 <= w <= 5) or e not in E or d not in D or s not in S:
            errs.append(f"희망 근무 오류(가중치 1~5): {e},{d},{s},{w}")
    for (e, d), b in inst.change_burden.items():
        if not (0 <= b <= 5):
            errs.append(f"변경 부담 0~5 범위 오류: {e},{d}")
    for k, v in list(inst.existing_minutes.items()) + list(inst.fairness_base.items()):
        if v < 0:
            errs.append(f"근로분은 0 이상: {k}")
    for e in inst.employees:
        if e.weekly_cap_minutes < 0 or e.contract_weekly_minutes < 0:
            errs.append(f"직원 {e.id}: 분 단위 값은 0 이상")
    if inst.baseline is not None:
        for (e, d), s in inst.baseline.items():
            if s is not None and s not in S:
                errs.append(f"기준 근무표 교대 참조 오류: {e},{d},{s}")
    if inst.today is not None:
        try:
            date.fromisoformat(inst.today)
        except ValueError:
            errs.append("today 형식 오류")
    return errs


def confirmation_blockers(inst: Instance) -> list[str]:
    """해가 있어도 확정을 막는 담당자 검토 항목."""
    b = []
    if not inst.policy.weekly_holiday_confirmed:
        b.append("WEEKLY_HOLIDAY_UNCONFIRMED: 주휴일 적용·지정 휴일 담당자 확인 필요")
    if not inst.policy.contract_minimum_verified:
        b.append("CONTRACT_MINIMUM_UNVERIFIED: 계약상 최소 보장시간·소정근로 충족 확인 필요")
    if inst.policy.exclusive_roles_required:
        b.append("UNSUPPORTED_EXCLUSIVE_ROLES: 중복 역할 동시 충족 불가 직무는 MVP 미지원")
    return b


def coverage_segments(inst: Instance, req: CoverageRequirement) -> list[tuple[int, int, list[str]]]:
    """요구 구간을 교대·휴게 경계로 분할. 각 조각에서 실근로 중인 교대 목록을 반환."""
    a, b = hhmm(req.start), hhmm(req.end)
    cuts = {a, b}
    for s in inst.shifts:
        pts = [s.start_min, s.end_min]
        if s.break_start is not None:
            pts += [hhmm(s.break_start), hhmm(s.break_end)]
        cuts.update(p for p in pts if a < p < b)
    pts = sorted(cuts)
    segs = []
    for lo, hi in zip(pts, pts[1:]):
        segs.append((lo, hi, [s.id for s in inst.shifts if s.is_working_at(lo)]))
    return segs
