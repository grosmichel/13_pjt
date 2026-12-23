"""시연/운영 구분을 없앤다. 실험용(demo_only) 규칙 상태와 매개변수 표시를 승인 상태로 통일한다."""

from django.db import migrations


def unify(apps, schema_editor):
    ConstraintRule = apps.get_model("planner", "ConstraintRule")
    for rule in ConstraintRule.objects.filter(status="demo_only"):
        rule.status = "approved"
        rule.save(update_fields=["status"])
    for rule in ConstraintRule.objects.filter(parameters__has_key="demo_only"):
        rule.parameters = {k: v for k, v in rule.parameters.items() if k != "demo_only"}
        rule.save(update_fields=["parameters"])


class Migration(migrations.Migration):
    dependencies = [("planner", "0005_law_rule")]
    operations = [migrations.RunPython(unify, migrations.RunPython.noop)]
