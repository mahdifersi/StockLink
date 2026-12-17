from django.db import migrations

CATEGORIES = [
    ("epicerie-seche", "Épicerie sèche", "بقالة جافة", None, 1),
    ("huiles", "Huiles", "زيوت", "epicerie-seche", 1),
    ("pates-semoule", "Pâtes et semoule", "عجين وسميد", "epicerie-seche", 2),
    ("conserves", "Conserves", "معلبات", "epicerie-seche", 3),
    ("sucre-cafe-the", "Sucre, café et thé", "سكر وقهوة وشاي", "epicerie-seche", 4),
    ("boissons", "Boissons sans alcool", "مشروبات", None, 2),
    ("eaux", "Eaux", "مياه", "boissons", 1),
    ("jus-sodas", "Jus et sodas", "عصائر ومشروبات غازية", "boissons", 2),
    ("hygiene", "Hygiène", "نظافة شخصية", None, 3),
    ("entretien", "Entretien", "مواد التنظيف", None, 4),
]


def forward(apps, schema_editor):
    Category = apps.get_model("catalog", "Category")
    for code, fr, ar, parent, pos in CATEGORIES:
        parent_obj = Category.objects.filter(code=parent).first() if parent else None
        Category.objects.get_or_create(code=code, defaults=dict(name_fr=fr, name_ar=ar, parent=parent_obj, position=pos))


class Migration(migrations.Migration):
    dependencies = [("catalog", "0001_initial")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
