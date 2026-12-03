import hashlib
import json

from django.db import migrations


def seed_rule(apps, schema_editor):
    config = {
        "engine_version": "DAILY_PROPORTIONAL_V1",
        "minute_scale": 6,
        "allocation": "PROPORTIONAL_LARGEST_REMAINDER",
        "overtime_threshold_minutes": 120,
        "regular_factor": "1.000000",
        "overtime_first_factor": "1.500000",
        "overtime_after_factor": "2.000000",
        "weekend_factor": "2.000000",
    }
    digest = hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    rule, _ = apps.get_model("calculations", "CalculationRuleVersion").objects.get_or_create(
        version="DAILY_PROPORTIONAL_V1", defaults={"config_hash": digest, "status": "DRAFT",
        "description": "Предварительная версия; Q01–Q04 требуют утверждения владельцем решения."},
    )
    apps.get_model("timesheets", "ReportingPeriod").objects.filter(calculation_rule__isnull=True).update(calculation_rule_id=rule.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("calculations", "0001_initial"),
        ("timesheets", "0002_reportingperiod_calculation_rule"),
    ]
    operations = [
        migrations.RunPython(seed_rule, migrations.RunPython.noop),
        migrations.RunSQL(
            """
            CREATE FUNCTION cp_calculation_config_immutable() RETURNS trigger AS $$
            BEGIN
              IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Calculation versions cannot be deleted' USING ERRCODE = '23514';
              END IF;
              IF (to_jsonb(NEW) - ARRAY['status', 'approved_by_id', 'approved_at'])
                 IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status', 'approved_by_id', 'approved_at']) THEN
                RAISE EXCEPTION 'Calculation configuration is immutable' USING ERRCODE = '23514';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            CREATE TRIGGER cp_calculation_config_guard BEFORE UPDATE OR DELETE
            ON calculations_calculationruleversion FOR EACH ROW
            EXECUTE FUNCTION cp_calculation_config_immutable();
            """,
            """
            DROP TRIGGER cp_calculation_config_guard ON calculations_calculationruleversion;
            DROP FUNCTION cp_calculation_config_immutable();
            """,
        ),
    ]
