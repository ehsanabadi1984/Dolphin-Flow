# Retained as a historical migration.
# Ordinary form field styles are stored on FormData (introduced in 0096).
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0096_formdata_field_styles"),
    ]

    operations = []
