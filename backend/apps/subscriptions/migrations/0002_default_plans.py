from django.db import migrations

PLANS = [
    # Demonstration values, editable from the platform administration.
    dict(code="trial", name="Essai 30 jours", monthly_price_millimes=0, max_published_offers=50, max_active_members=2,
         duration_days=30, is_trial=True, position=0),
    dict(code="essentiel", name="Essentiel", monthly_price_millimes=49000, max_published_offers=300, max_active_members=3,
         duration_days=30, is_trial=False, position=1),
    dict(code="pro", name="Pro", monthly_price_millimes=99000, max_published_offers=2000, max_active_members=10,
         duration_days=30, is_trial=False, position=2),
]


def forward(apps, schema_editor):
    Plan = apps.get_model("subscriptions", "Plan")
    for p in PLANS:
        Plan.objects.get_or_create(code=p["code"], defaults=p)


class Migration(migrations.Migration):
    dependencies = [("subscriptions", "0001_initial")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
