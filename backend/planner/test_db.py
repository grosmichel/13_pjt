"""DB 제약·개발용 적재의 회귀 테스트. V4_ZIP은 별도 보관한 원본 ZIP의 경로."""

import io
import json
import os
import secrets
from datetime import timedelta
from pathlib import Path

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from .models import (
    Comment,
    Employee,
    EmployeeConsent,
    LeaveRequest,
    Membership,
    Post,
    ShiftAssignment,
    SourceScenario,
    User,
    Workplace,
)

pytestmark = pytest.mark.django_db


def test_migrated_tables():
    models = list(apps.get_app_config("planner").get_models())
    # ERD 26개 + 팀 합의로 추가한 근무 가능 패턴(availability_pattern)
    assert len(models) == 27
    foreign = 0
    with connection.cursor() as cursor:
        for model in models:
            meta = model._meta
            cols = connection.introspection.get_table_description(cursor, meta.db_table)
            assert {f.column for f in meta.fields} == {col.name for col in cols}
            constraints = connection.introspection.get_constraints(
                cursor, meta.db_table
            )
            assert all(c.name in constraints for c in meta.constraints)
            for constraint in constraints.values():
                foreign += bool(constraint["foreign_key"])
    assert foreign == 44  # availability_pattern.employee_id 추가


def test_negative_and_duplicate_protected_and_cascading():
    u = User.objects.create_user(username="db-check")
    attributes = dict(name="테스트", industry="서비스", work_system="일반", revision=0)
    with pytest.raises(IntegrityError), transaction.atomic():
        Workplace.objects.create(**attributes, headcount=-1)
    w = Workplace.objects.create(**attributes, headcount=1)
    m = Membership.objects.create(workplace=w, user=u, role="manager", is_active=True)
    with pytest.raises(IntegrityError), transaction.atomic():
        Membership.objects.create(workplace=w, user=u, role="employee", is_active=True)
    with pytest.raises(ProtectedError):
        w.delete()
    assert Membership.objects.filter(pk=m.pk).exists()
    p = Post.objects.create(title="게시물", content="내용", author=u)
    c = Comment.objects.create(post=p, content="댓글", author=u)
    p.delete()
    assert not Comment.objects.filter(pk=c.pk).exists()


def test_bad_zip_or_production_does_not_write(tmp_path, settings):
    path = tmp_path / "invalid.zip"
    path.write_bytes(b"incorrect data")
    settings.APP_MODE = "production"
    with pytest.raises(CommandError, match="실험"):
        call_command("import_v4_data", str(path))
    with pytest.raises(CommandError, match="실험"):
        call_command("set_demo_password", "demo_a_manager")
    settings.APP_MODE = "demo"
    with pytest.raises(CommandError, match="해시"):
        call_command("import_v4_data", str(path))
    assert not User.objects.exists()


@pytest.fixture
def archive(settings, tmp_path):
    if not os.getenv("V4_ZIP"):
        pytest.skip("전체 데이터 검증에는 V4_ZIP이 필요합니다.")
    settings.APP_MODE = "demo"
    settings.BASE_DIR = tmp_path
    return str(Path(os.environ["V4_ZIP"]).resolve())


def test_fixture_and_idempotence(archive, tmp_path, monkeypatch):
    target = tmp_path / "fixture.json"
    log = io.StringIO()
    call_command("import_v4_data", archive, "--fixture", str(target), stdout=log)
    assert "inserted 4616, errors=0" in log.getvalue()
    assert len(json.loads(target.read_bytes())) == 4616
    assert Employee.objects.count() == 84
    assert (
        SourceScenario.objects.filter(
            original_data__classification="actual_daily_work_hours"
        ).count()
        == 1000
    )
    assert ShiftAssignment.objects.count() == 1680
    assert EmployeeConsent.objects.filter(status="pending").count() == 10
    assert timezone.localtime(
        LeaveRequest.objects.get(pk=1).start_at
    ).utcoffset() == timedelta(hours=9)
    manager = User.objects.get(username="demo_a_manager")
    assert not manager.has_usable_password()
    password = secrets.token_urlsafe(25)
    monkeypatch.setattr(
        "planner.management.commands.set_demo_password.getpass", lambda _: password
    )
    call_command("set_demo_password", manager.username)
    call_command("import_v4_data", archive, stdout=log)
    assert "verified (no-op) 4616" in log.getvalue()
    manager.refresh_from_db()
    assert manager.check_password(password)
    call_command("validate_v4_data", archive)
    # 같은 건수라도 내용이 바뀌었다면 기존 데이터를 보존한다.
    Workplace.objects.filter(pk=1).update(revision=15)
    with pytest.raises(CommandError, match="불일치"):
        call_command("import_v4_data", archive)
    assert Workplace.objects.get(pk=1).revision == 15


def test_import_rollback_if_output_already_exists(archive, tmp_path):
    target = tmp_path / "fixture.json"
    target.write_text("[]", encoding="utf8")
    with pytest.raises(CommandError, match="다른 파일"):
        call_command("import_v4_data", archive, "--fixture", str(target))
    assert not User.objects.exists()
    assert not ShiftAssignment.objects.exists()
    assert target.read_text(encoding="utf8") == "[]"


def test_audit_sources(archive):
    report = io.StringIO()
    call_command("audit_v4_sources", archive, stdout=report)
    assert "CMS sample=100000, employee-days=99630" in report.getvalue()
    assert "MatchRN intervals=8270" in report.getvalue()
