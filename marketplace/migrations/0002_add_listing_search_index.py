"""Міграція оптимізації запитів: додавання складеного індексу (Етап 4)."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("marketplace", "0001_initial"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="listing",
            index=models.Index(
                fields=["status", "category", "-created_at"],
                name="idx_listing_status_cat_created",
            ),
        ),
    ]
