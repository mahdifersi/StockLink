"""Private upload validation: size, real type (magic bytes), extension; random names; no active formats."""

import uuid
from pathlib import Path

import filetype
from django.conf import settings

from apps.common.errors import invalid

ALLOWED = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}


def validate_and_store(uploaded, subdir):
    max_bytes = settings.STOCKLINK["UPLOAD_MAX_BYTES"]
    if uploaded.size > max_bytes:
        raise invalid("FILE_TOO_LARGE", "Fichier trop volumineux (5 Mo maximum).")
    name = uploaded.name or "file"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED:
        raise invalid("FILE_TYPE", "Format refusé. Formats acceptés : PDF, PNG, JPEG, WEBP.")
    head = uploaded.read(262)
    uploaded.seek(0)
    kind = filetype.guess(head)
    if kind is None or kind.mime != ALLOWED[ext]:
        raise invalid("FILE_TYPE", "Le contenu du fichier ne correspond pas à son extension.")
    storage_name = f"{subdir}/{uuid.uuid4().hex}.{ext}"
    target = Path(settings.PRIVATE_MEDIA_ROOT) / storage_name
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "wb") as fh:
        for chunk in uploaded.chunks():
            fh.write(chunk)
    return {
        "original_name": Path(name).name[:200],
        "storage_name": storage_name,
        "content_type": ALLOWED[ext],
        "size": uploaded.size,
    }


def private_file_response(storage_name, content_type, download_name):
    from django.http import FileResponse

    path = Path(settings.PRIVATE_MEDIA_ROOT) / storage_name
    if not path.exists():
        from apps.common.errors import not_found

        raise not_found("Fichier introuvable.")
    response = FileResponse(
        open(path, "rb"), content_type=content_type, as_attachment=True, filename=download_name
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
