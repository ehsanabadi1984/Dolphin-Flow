# Store ordinary field styles on FormData, where draft values are persisted.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0097_move_field_styles_to_step_execution"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="workflowstepexecution",
            name="field_styles",
        ),
        migrations.AddField(
            model_name="formdata",
            name="field_styles",
            field=models.JSONField(
                blank=True,
                default=dict,
                verbose_name="سبک نمایشی فیلدهای عادی",
            ),
        ),
    ]
