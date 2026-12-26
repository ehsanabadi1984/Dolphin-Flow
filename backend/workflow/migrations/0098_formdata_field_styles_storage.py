# Retained as a historical migration.
# Field styles remain on FormData; no schema change is required here.
from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("workflow", "0097_move_field_styles_to_step_execution"),
    ]

    operations = []
