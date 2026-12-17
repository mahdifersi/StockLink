"""Writes the demo import files (valid CSV, CSV with errors, valid XLSX) for seller A of seed_demo."""

import csv
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.catalog.imports import COLUMNS

VALID = [
    # Updates of seed_demo offers (same pack and rules, new price/stock)
    ["HUILE-12", "06194000000017", "Huile de tournesol 1 L", "زيت دوار الشمس 1 لتر", "Safia", "huiles", "12", "2", "2", "24,000", "180", "10"],
    ["A-000123", "06194000000123", "Riz long grain 1 kg", "أرز طويل الحبة 1 كغ", "Riz d'Or", "epicerie-seche", "10", "2", "1", "31,500", "150", "10"],
    ["A-000215", "06194000000215", "Spaghetti 500 g", "سباغيتي 500 غ", "Randa", "pates-semoule", "20", "2", "1", "21,000", "220", "15"],
    # New references
    ["A-HARISSA-24", "06194000100011", "Harissa 380 g", "هريسة 380 غ", "Le Phare du Cap Bon", "epicerie-seche", "24", "1", "1", "57,600", "80", "10"],
    ["A-THON-48", "06194000100028", "Thon à l'huile 160 g", "تن بالزيت 160 غ", "Sidi Daoud", "epicerie-seche", "48", "1", "1", "182,400", "40", "5"],
    ["A-BISCUIT-30", "06194000100035", "Biscuits secs 100 g", "بسكويت 100 غ", "Saïda", "epicerie-seche", "30", "2", "2", "15,000", "120", "10"],
]
ERRORS = [
    ["HUILE-12", "06194000000017", "Huile de tournesol 1 L", "", "Safia", "huiles", "6", "2", "2", "24,000", "180", "10"],  # pack change
    ["BAD SKU!", "06194000100042", "Produit avec SKU invalide", "", "", "epicerie-seche", "12", "1", "1", "10,000", "10", "0"],
    ["A-DOUBLE", "06194000100059", "Ligne dupliquée", "", "", "epicerie-seche", "12", "1", "1", "10,000", "10", "0"],
    ["A-DOUBLE", "06194000100059", "Ligne dupliquée", "", "", "epicerie-seche", "12", "1", "1", "10,000", "10", "0"],
    ["A-PRIX", "06194000100066", "Prix ambigu", "", "", "epicerie-seche", "12", "1", "1", "1.234,500", "10", "0"],
    ["A-STOCK", "06194000100073", "Stock négatif", "", "", "epicerie-seche", "12", "1", "1", "12,000", "-5", "0"],
    ["A-CAT", "06194000100080", "Catégorie inconnue", "", "", "fruits-exotiques", "12", "1", "1", "12,000", "10", "0"],
    ["A-GTIN", "12AB", "GTIN invalide", "", "", "epicerie-seche", "12", "1", "1", "12,000", "10", "0"],
    ["A-PRECIS", "06194000100097", "Prix trop précis", "", "", "epicerie-seche", "12", "1", "1", "12,0005", "10", "0"],
]
XLSX = [
    ["A-000062", "06194000000062", "Eau minérale 1,5 L", "مياه معدنية 1.5 لتر", "Safia Eau", "eaux", "6", "1", "1", "3,800", "300", "20"],
    ["A-COUSCOUS-5", "06194000100103", "Couscous fin 5 kg", "كسكسي رقيق 5 كغ", "Diari", "pates-semoule", "4", "1", "1", "38,000", "60", "5"],
    ["A-CHAMIA-12", "06194000100110", "Halwa chamia 400 g", "حلوى شامية 400 غ", "Saïda", "epicerie-seche", "12", "1", "1", "64,800", "45", "5"],
]


class Command(BaseCommand):
    help = "Écrit les fichiers d'import de démonstration (pour le grossiste A de seed_demo)."

    def add_arguments(self, parser):
        parser.add_argument("--out", default=str(Path(__file__).resolve().parents[5] / "docs" / "demo"))

    def handle(self, *args, out, **opts):
        from openpyxl import Workbook

        target = Path(out)
        target.mkdir(parents=True, exist_ok=True)
        for name, rows in (("catalogue-valide.csv", VALID), ("catalogue-avec-erreurs.csv", ERRORS)):
            with open(target / name, "w", encoding="utf-8-sig", newline="") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(COLUMNS)
                w.writerows(rows)
        wb = Workbook()
        ws = wb.active
        ws.title = "catalogue"
        ws.append(COLUMNS)
        for r in XLSX:
            ws.append(r)
        for col in ("A", "B"):
            for cell in ws[col]:
                cell.number_format = "@"
        wb.save(target / "catalogue-valide.xlsx")
        self.stdout.write(f"Fichiers écrits dans {target}")
