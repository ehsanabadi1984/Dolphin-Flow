# Store display styles for ordinary, non-repeatable form fields.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0095_workflowtransitionexecution_superseded"),
    ]

    operations = [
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
