"""업무 ERD와 별도로 계정별 사례 사본을 보관한다. 로그인 세션과 수명이 다르다."""

import json
import os
import tempfile
from hashlib import sha256
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .common import Conflict
from .models import SourceScenario, User

FIELDS = {
    "actual_daily_work_hours": ("work_hours", "job_codes", "over_24h_flag"),
    "actual_reported_interval": ("weekday", "start", "end", "elapsed_minutes"),
    "actual_calendar": ("일자", "근무유형", "요일유형"),
    "actual_aggregate": ("variable", "value", "companies", "workers"),
    "external_synthetic": ("instance", "size", "pressure", "horizon"),
}


class WorkspaceError(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = (
        "개인 작업공간을 열거나 저장할 수 없습니다. 저장 경로와 권한을 확인하세요."
    )


class CopyInput(serializers.Serializer):
    scenario_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    working_minutes = serializers.IntegerField(min_value=1, max_value=1440)
    note = serializers.CharField(
        required=False, max_length=300, allow_blank=True, default=""
    )


def private_path(user):
    # DB를 다시 만들고 같은 사용자 번호를 발급해도 이전 파일을 열지 않는다.
    identity = f"{user.pk}/{user.date_joined.isoformat()}/{user.username}"
    return settings.WORKSPACE_DIR / (sha256(identity.encode()).hexdigest() + ".json")


def read_items(file):
    try:
        items = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(items, list) or not all(
            isinstance(i, dict)
            and {"id", "version", "scenario_id", "snapshot"} <= i.keys()
            for i in items
        ):
            raise WorkspaceError()
        return items
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise WorkspaceError() from exc


def write_items(file, items):
    temp = None
    try:
        file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=file.parent, delete=False
        ) as stream:
            temp = stream.name
            json.dump(items, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, file)
    except (OSError, ValueError) as exc:
        if temp:
            try:
                os.unlink(temp)
            except OSError:
                pass
        raise WorkspaceError() from exc


def copy_item(data):
    row = get_object_or_404(
        SourceScenario.objects.select_related("dataset"), pk=data["scenario_id"]
    )
    source = row.original_data
    kind = source.get("classification")
    if kind not in FIELDS:
        raise serializers.ValidationError("지원하는 사례 유형을 확인하세요.")
    snapshot = {
        k: source[k]
        for k in FIELDS[kind]
        if k in source and type(source[k]) in (str, bool, int, float)
    }
    return dict(
        data,
        id=str(uuid4()),
        version=1,
        created_at=timezone.now().isoformat(),
        title=row.dataset.title,
        source_key=row.source_key,
        source_version=row.dataset.version,
        license=row.dataset.license,
        classification=kind,
        snapshot=snapshot,
    )


@api_view(["GET", "POST", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def workspace(request):
    if request.method in ("GET", "HEAD"):
        return Response(read_items(private_path(request.user)))
    body = request.data
    # 같은 계정의 두 탭이 동시에 수정해도 갱신을 잃지 않도록 계정 행으로 직렬화한다.
    with transaction.atomic():
        user = get_object_or_404(
            User.objects.select_for_update(), pk=request.user.pk, is_active=True
        )
        file = private_path(user)
        items = read_items(file)
        if request.method == "POST":
            if set(body) - set(CopyInput().fields):
                raise serializers.ValidationError(
                    "원본 번호, 목표와 메모만 입력하세요."
                )
            form = CopyInput(data=body)
            form.is_valid(raise_exception=True)
            if len(items) >= 20:
                raise Conflict("개인 작업공간은 최대 20건입니다.")
            if any(
                i["scenario_id"] == form.validated_data["scenario_id"] for i in items
            ):
                raise Conflict(
                    "이미 복사한 사례입니다. 저장된 목표와 메모를 수정하세요."
                )
            items.insert(0, copy_item(form.validated_data))
        else:
            item = next((i for i in items if i["id"] == body.get("id")), None)
            if item is None:
                raise NotFound()
            if (
                type(body.get("version")) is not int
                or item["version"] != body["version"]
            ):
                raise Conflict()
            if request.method == "DELETE":
                items.remove(item)
            else:
                if set(body) != {"id", "version", "note", "working_minutes"}:
                    raise serializers.ValidationError(
                        "목표와 메모만 변경할 수 있습니다."
                    )
                form = CopyInput(data=dict(body, scenario_id=item["scenario_id"]))
                form.is_valid(raise_exception=True)
                item.update(form.validated_data, version=item["version"] + 1)
        write_items(file, items)
    return Response(
        items,
        status=(
            status.HTTP_201_CREATED if request.method == "POST" else status.HTTP_200_OK
        ),
    )


urlpatterns = [path("datasets/workspace/", workspace)]
