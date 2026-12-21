"""v4 외부 자료를 DB에 쓰지 않고 검증한다. 개인 식별자와 행 내용은 출력하지 않는다."""

import csv
import hashlib
import math
import json
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from io import BytesIO, TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from django.core.management.base import BaseCommand

from ..v4 import ROOT, ZIP_HASH, require


class Command(BaseCommand):
    help = "팀 내부용 ZIP의 CRC, 근로시간 집계, 실제·합성 자료별 수량 대조"

    def add_arguments(self, parser):
        parser.add_argument("archive", type=Path)

    def handle(self, *args, **options):
        raw = options["archive"].read_bytes()
        require(hashlib.sha256(raw).hexdigest() == ZIP_HASH, "v4 해시 불일치")
        with ZipFile(BytesIO(raw)) as archive:
            require(archive.testzip() is None, "CRC 오류")
            self.stdout.write(
                f"files={sum(not f.is_dir() for f in archive.infolist())}, CRC OK"
            )

            def read_json(path):
                return json.loads(archive.read(ROOT + path + ".json"))

            def read_csv(path):
                with archive.open(ROOT + "external/" + path + ".csv") as source:
                    with TextIOWrapper(
                        source, encoding="utf-8-sig", newline=""
                    ) as text:
                        yield from csv.DictReader(text)

            def key(row):
                return (
                    row["facility_key"],
                    row["STATE"],
                    row["employee_key"],
                    row["date"],
                )

            scenarios = read_json("db/source_scenario")
            counts = Counter(r["dataset_id"] for r in scenarios)
            for ds in read_json("db/dataset"):
                self.stdout.write(f"{ds['title']} = {counts[ds['id']]}")
            cms = {
                key(s["original_data"]): s["original_data"]
                for s in scenarios
                if s["dataset_id"] == 1
            }
            require(len(cms) == counts[1] == 1000, "CMS 중복 또는 건수 불일치")
            totals = defaultdict(list)
            seen = set()
            samples = 0
            for row in read_csv("cms_sample_rows"):
                require(row["source_row"] not in seen, "CMS 중복 원본 행")
                seen.add(row["source_row"])
                totals[key(row)].append(float(row["hours"]))
                samples += 1
            self.stdout.write(f"CMS sample={samples}, employee-days={len(totals)}")
            for row in read_csv("cms_employee_day"):
                amount = Decimal(row["work_hours"])
                # prepare.py의 부동소수점 합계를 재현한다. 허용 오차 없이 CSV 출력값을 대조한다.
                values = totals.pop(key(row), None)
                require(
                    values and Decimal(str(math.fsum(values))) == amount,
                    "CMS 집계 불일치",
                )
                source = cms.pop(key(row), None)
                if source is not None:
                    require(
                        amount == Decimal(str(source["work_hours"]))
                        and row["job_codes"] == source["job_codes"],
                        "CMS 근로시간 또는 직무코드 불일치",
                    )
            require(not totals and not cms, "CMS 누락")
            intervals = 0
            for row in read_csv("matchrn_intervals"):
                delta = datetime.fromisoformat(row["end"]) - datetime.fromisoformat(
                    row["start"]
                )
                require(
                    delta.total_seconds() == float(row["elapsed_minutes"]) * 60,
                    "MatchRN 시간차 불일치",
                )
                intervals += 1
            self.stdout.write(f"MatchRN intervals={intervals}")
            events = sum(
                int(row["event_count"])
                for row in read_csv("uci_absence_duration_distribution")
            )
            self.stdout.write(f"UCI events={events}")
            for name in (
                "koen_calendar",
                "koen_calendar_decoded",
                "insacheck_leave",
                "arp_catalogue",
            ):
                self.stdout.write(f"{name}={sum(1 for _ in read_csv(name))}")
            for name in (
                "synthetic/test_scenarios",
                "experiments/rotating_rosters",
                "experiments/event_scenarios",
                "experiments/tiny_oracle",
                "rules/ai_reference_chunks",
                "rules/reference_rule_candidates",
            ):
                self.stdout.write(f"{name}={len(read_json(name))}")
