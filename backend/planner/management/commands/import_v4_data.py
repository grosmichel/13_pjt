import json
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError, connection, transaction

from ..v4 import ZIP_HASH, check_relations, columns, read_archive, require


def write_file(path, data):
    # 기존 파일을 다른 내용으로 덮어쓰지 않는다.
    path = Path(path)
    require(path.suffix == ".json", "출력 경로에 .json 확장자를 사용하세요.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(path.read_bytes() == data, f"{path} 에 다른 파일이 있습니다.")
    else:
        with path.open("xb") as output:
            output.write(data)


def validate_content(rows):
    connection.check_constraints(table_names=[m._meta.db_table for m in rows])
    for model, group in rows.items():
        table = model._meta.db_table
        fields = [f.attname for f in columns(model).values() if f.name != "password"]
        expected = {o.pk: tuple(getattr(o, k) for k in fields) for o in group}
        require(model.objects.count() == len(expected), f"{table} 건수 불일치")
        for row in model.objects.values_list("pk", *fields).iterator():
            require(
                row[1:] == expected.get(row[0]),
                f"{table} #{row[0]} 기준 데이터와 불일치",
            )


class Command(BaseCommand):
    help = "빈 실험 DB에 전체 v4를 적재한다. 다른 데이터가 있으면 중단한다."
    verify_only = False

    def add_arguments(self, parser):
        parser.add_argument("archive", type=Path)
        parser.add_argument("--sql", type=Path, help="대조할 ERD SQL 파일")
        if not self.verify_only:
            parser.add_argument(
                "--fixture", type=Path, help="로컬 Django JSON fixture 출력 경로"
            )

    def handle(self, *args, **options):
        require(settings.APP_MODE == "demo", "실험 모드 전용 명령입니다.")
        try:
            tables, fixture, metadata = read_archive(options["archive"], options["sql"])
            self.stdout.write("SHA256 " + ZIP_HASH)
            data = json.dumps(fixture, ensure_ascii=False)
            rows = {m: [] for m in tables}
            for item in serializers.deserialize("json", data):
                obj = item.object
                rows[type(obj)].append(obj)
            check_relations(rows)
            with transaction.atomic():
                before = {m: m.objects.count() for m in tables}
                inserting = not self.verify_only and not any(before.values())
                if inserting:
                    for model, group in rows.items():
                        model.objects.bulk_create(group, batch_size=200)
                validate_content(rows)
                if not self.verify_only:
                    write_file(
                        settings.BASE_DIR / "fixtures" / "shift_metadata.json", metadata
                    )
                    if options.get("fixture"):
                        write_file(options["fixture"], data.encode())
                after = {m: m.objects.count() for m in tables}
        except (DatabaseError, OSError) as exc:
            raise CommandError(
                f"적재 또는 검증 중단 ({type(exc).__name__}). DB와 경로를 확인하세요."
            ) from None
        self.stdout.write("table before after")
        for model in tables:
            self.stdout.write(f"{model._meta.db_table} {before[model]} {after[model]}")
        action = "inserted" if inserting else "verified (no-op)"
        self.stdout.write(
            self.style.SUCCESS(f"{action} {sum(after.values())}, errors=0")
        )
