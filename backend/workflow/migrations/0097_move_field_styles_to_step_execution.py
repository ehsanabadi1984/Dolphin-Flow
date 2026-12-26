# Keep ordinary form field styles on the current FormData record.
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0096_formdata_field_styles"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="workflowstepexecution",
            name="field_styles",
        ),
    ]
