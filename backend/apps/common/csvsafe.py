import csv
import io
import re

from django.http import HttpResponse

_NUMBER = re.compile(r"^-?\d+([.,]\d+)?$")


def neutralize(value):
    """Prevent CSV/formula injection: prefix cells starting with = + - @ tab or CR (unless plain numbers)."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in "=+-@\t\r" and not _NUMBER.match(text):
        return "'" + text
    return text


def csv_response(filename, header, rows):
    buf = io.StringIO()
    buf.write("﻿")  # UTF-8 BOM so spreadsheet tools detect the encoding
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(header)
    for row in rows:
        writer.writerow([neutralize(v) for v in row])
    resp = HttpResponse(buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp["Cache-Control"] = "private, no-store"
    return resp
