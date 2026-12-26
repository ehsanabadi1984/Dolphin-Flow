# Move ordinary form field styles onto each step execution snapshot.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0096_formdata_field_styles"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="formdata",
            name="field_styles",
        ),
        migrations.AddField(
            model_name="workflowstepexecution",
            name="field_styles",
            field=models.JSONField(
                blank=True,
                default=dict,
                verbose_name="سبک نمایشی فیلدهای عادی",
            ),
        ),
    ]
