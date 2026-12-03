from django.db import migrations


def snapshot_existing_labels(apps, schema_editor):
    model = apps.get_model("employees", "EmployeeAssignmentHistory")
    for item in model.objects.select_related("department", "position").iterator(chunk_size=1000):
        model.objects.filter(pk=item.pk).update(
            department_name_snapshot=item.department.name,
            position_name_snapshot=item.position.name,
        )


class Migration(migrations.Migration):
    dependencies = [("employees", "0002_alter_employeeassignmenthistory_options_and_more")]
    operations = [migrations.RunPython(snapshot_existing_labels, migrations.RunPython.noop)]
