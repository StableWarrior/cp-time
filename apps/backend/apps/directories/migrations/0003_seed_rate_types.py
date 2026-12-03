from django.db import migrations


def seed_rates(apps, schema_editor):
    model = apps.get_model("directories", "RateType")
    for code, name in [("REGULAR", "Работа по норме"), ("OVERTIME", "Сверхурочная работа"),
                       ("WEEKEND_HOLIDAY", "Выходные и праздники")]:
        model.objects.get_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("directories", "0002_ratetype_worktype_alter_position_options_and_more")]
    operations = [migrations.RunPython(seed_rates, migrations.RunPython.noop)]
