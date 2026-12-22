"""검증된 교육용 ZIP만 지원한다. ZIP의 SQL이나 Python 코드는 실행하지 않는다."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from django.apps import apps
from django.core.management.base import CommandError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from planner.models import User

ZIP_HASH = "2ac47c773264554539ffbc06c4e75c389760adf38a55404f21ec107105c6ad41"
SQL_HASH = "6eebf94883c015442367cf3365e83ac20218532ff1c94656317ca49efb4f0aa6"
ROOT = "roster_prepared_v4/"
SEOUL = ZoneInfo("Asia/Seoul")


def require(ok, message):
    if not ok:
        raise CommandError(message)


def columns(model):
    fields = model._meta.fields
    if model is User:
        # Django 내부 인증 필드는 ERD와 비교하지 않는다.
        fields = [
            f
            for f in fields
            if f.column in ("id", "username", "email", "password", "is_active")
        ]
    # 원본 SQL의 열만 비교한다. 이후 추가한 필드는 Django 마이그레이션으로 관리한다.
    extensions = {"post": {"workplace_id", "category"}, "company_policy": {"end_date"}}
    return {
        f.column: f for f in fields
        if f.column not in extensions.get(model._meta.db_table, ())
    }


def check_expression(condition):
    # 정해진 DDL에서 사용하는 비교식만 안전하게 변환한다.
    special = {
        "effective_to IS NULL OR effective_to >= effective_from": Q(
            effective_to__isnull=True
        )
        | Q(effective_to__gte=F("effective_from")),
        "NOT (law_version_id IS NOT NULL AND relaxable = TRUE)": ~Q(
            law_version__isnull=False, relaxable=True
        ),
        "old_shift_id IS NOT NULL OR new_shift_id IS NOT NULL": Q(
            old_shift__isnull=False
        )
        | Q(new_shift__isnull=False),
    }
    if condition in special:
        return special[condition]
    left, op, right = condition.split()
    suffix = {">": "__gt", ">=": "__gte"}[op]
    return Q(**{left + suffix: int(right) if right.isdigit() else F(right)})


def verify_schema(sql):
    require(hashlib.sha256(sql).hexdigest() == SQL_HASH, "06_ERD.sql 해시 불일치")
    tables = {
        m._meta.db_table: m
        for m in apps.get_app_config("planner").get_models()
        if m._meta.db_table != "availability_pattern"
    }
    parts = re.findall(r"CREATE TABLE (\w+) \(\n(.*?)\n\) COMMENT=", sql.decode(), re.S)
    require(
        len(parts) == len(tables) == 26 and set(dict(parts)) == set(tables),
        "테이블 목록 불일치",
    )
    kinds = {
        "BIGINT": (models.BigAutoField, models.ForeignKey),
        "VARCHAR": models.CharField,
        "TEXT": models.TextField,
        "INTEGER": models.IntegerField,
        "DATE": models.DateField,
        "DATETIME": models.DateTimeField,
        "TIME": models.TimeField,
        "BOOLEAN": models.BooleanField,
        "JSON": models.JSONField,
    }
    result = []
    for table, body in parts:
        model = tables[table]
        cols = columns(model)
        definitions = re.findall(
            r"^  (\w+) (\w+)(?:\((\d+)\))? (NOT NULL|NULL)", body, re.M
        )
        require({d[0] for d in definitions} == set(cols), f"{table} 열 불일치")
        for key, kind, length, null in definitions:
            f = cols[key]
            label = f"{table}.{key}"
            require(
                isinstance(f, kinds[kind])
                and not (kind == "DATE" and isinstance(f, models.DateTimeField)),
                label + " 타입",
            )
            require(not length or f.max_length == int(length), label + " 길이")
            require(
                f.null == (null == "NULL") and f.primary_key == (key == "id"),
                label + " NULL/PK",
            )
            require(not f.has_db_default(), label + " DB 기본값")
            if f.has_default():
                require(
                    (model is User and key == "is_active" and f.default is True)
                    or (
                        key in ("created_at", "updated_at", "fetched_at")
                        and f.default is timezone.now
                    ),
                    label + " 예상하지 않은 앱 기본값",
                )
        actual_fk = {}
        for key, f in cols.items():
            if f.is_relation:
                actual_fk[key] = f.related_model._meta.db_table
                policy = (
                    models.CASCADE
                    if table == "comment" and key == "post_id"
                    else models.PROTECT
                )
                require(
                    f.remote_field.on_delete is policy
                    and f.target_field.column == "id",
                    f"{table}.{key} FK 정책",
                )
        require(
            actual_fk
            == dict(re.findall(r"FOREIGN KEY \((\w+)\) REFERENCES (\w+) \(id\)", body)),
            table + " FK",
        )
        unique = {(k,) for k, f in cols.items() if f.unique and not f.primary_key}
        checks = []
        for constraint in model._meta.constraints:
            if isinstance(constraint, models.UniqueConstraint):
                unique.add(
                    tuple(model._meta.get_field(k).column for k in constraint.fields)
                )
            elif isinstance(constraint, models.CheckConstraint):
                if not (table == "company_policy" and constraint.name == "ck_company_policy_dates"):
                    checks.append(constraint.condition)
        require(
            unique
            == {tuple(s.split(",")) for s in re.findall(r"UNIQUE \((.*?)\)", body)},
            table + " UNIQUE",
        )
        require(
            checks
            == [check_expression(s) for s in re.findall(r"CHECK \((.*)\)", body)],
            table + " CHECK",
        )
        result.append(model)
    return result


def read_archive(path, sql_path=None):
    raw = Path(path).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ZIP_HASH, "원본 v4 전체 ZIP 해시 불일치")
    fixture = []
    with ZipFile(BytesIO(raw)) as archive:
        sql = archive.read(ROOT + "db/schema_reference.sql")
        if sql_path:
            require(
                Path(sql_path).read_bytes() == sql, "외부 ERD SQL과 v4 기준 SQL 불일치"
            )
        models_in_order = verify_schema(sql)
        metadata = archive.read(ROOT + "synthetic/shift_metadata.json")
        for model in models_in_order:
            table = model._meta.db_table
            fields = columns(model)
            for row in json.loads(archive.read(ROOT + "db/" + table + ".json")):
                require(set(row) == set(fields), table + " 원본 필드 불일치")
                record = {}
                for key, value in row.items():
                    f = fields[key]
                    if f.primary_key:
                        continue
                    if isinstance(f, models.DateTimeField) and value is not None:
                        # 팀 시간대 기준으로 naive 일시를 명시적으로 변환한다.
                        dt = datetime.fromisoformat(value)
                        value = (
                            timezone.make_aware(dt, SEOUL)
                            if timezone.is_naive(dt)
                            else dt
                        ).isoformat()
                    if f.name == "password":
                        value = "!"
                    record[f.name] = value
                fixture.append(
                    {
                        "model": model._meta.label_lower,
                        "pk": row["id"],
                        "fields": record,
                    }
                )
    require(len(fixture) == 4616, "전체 레코드 수 불일치")
    return models_in_order, fixture, metadata


def check_relations(rows):
    """FK를 따라 도달한 모든 사업장이 일치해야 한다. 사용자 계정은 여러 소속이 가능하다."""
    business = {}
    periods = defaultdict(list)
    spent = defaultdict(int)
    charged = defaultdict(int)
    for model, objects in rows.items():
        table = model._meta.db_table
        for obj in objects:
            label = f"{table} #{obj.pk}"
            key = (model, obj.pk)
            require(key not in business, label + " 중복 PK")
            sites = {obj.pk} if table == "workplace" else set()
            for f in model._meta.fields:
                if f.is_relation and getattr(obj, f.attname) is not None:
                    ref = (f.related_model, getattr(obj, f.attname))
                    require(ref in business, label + " 누락 FK " + f.column)
                    sites.update(business[ref])
            require(len(sites) <= 1, label + " 타 사업장 참조")
            business[key] = sites
            if table == "employment_contract":
                periods[obj.employee_id].append((obj.effective_from, obj.effective_to))
            if table == "leave_transaction":
                require(
                    obj.amount_minutes < 0 and obj.transaction_type == "use",
                    label + " 원본 장부 방향",
                )
                spent[obj.grant_id] -= obj.amount_minutes
                charged[obj.request_id] -= obj.amount_minutes
            if table == "employee_consent":
                require(
                    obj.status == "pending"
                    and obj.responded_at is None
                    and obj.confirmed_by_id is None,
                    label + " 초기 동의 불일치",
                )
    for dates in periods.values():
        dates.sort(key=lambda x: x[0])
        for (_, end), (start, _) in zip(dates, dates[1:]):
            require(end and end < start, "근로계약 기간 중복")
    by_table = {m._meta.db_table: {o.pk: o for o in group} for m, group in rows.items()}
    for entry in by_table["leave_transaction"].values():
        grant = by_table["leave_grant"][entry.grant_id]
        leave = by_table["leave_request"][entry.request_id]
        require(
            grant.employee_id == leave.employee_id
            and spent[grant.pk] <= grant.granted_minutes,
            "연차 거래 직원 또는 잔여 불일치",
        )
        require(
            grant.granted_date
            <= leave.start_at.astimezone(SEOUL).date()
            <= grant.expiry_date,
            "부여일 범위 불일치",
        )
    for leave in by_table["leave_request"].values():
        require(
            charged[leave.pk]
            == (leave.requested_minutes if leave.status == "approved" else 0),
            "연차 사용량 불일치",
        )
    for a in by_table["shift_assignment"].values():
        v = by_table["schedule_version"][a.version_id]
        s = by_table["schedule"][v.schedule_id]
        require(
            s.start_date <= a.work_date <= s.end_date
            and v.status == "draft"
            and v.solver_status == "NOT_RUN",
            "원본 근무표 기간 또는 버전 불일치",
        )
