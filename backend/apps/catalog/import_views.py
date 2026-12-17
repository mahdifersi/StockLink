import io

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.catalog import imports
from apps.catalog.models import ImportBatch
from apps.common.csvsafe import csv_response, neutralize
from apps.common.errors import BusinessError, invalid, not_found
from apps.common.views import OrgAPIView


def seller_imports_ctx(view):
    ctx = view.ctx
    ctx.require_seller("imports")
    ctx.require_approved()
    return ctx


class ImportsView(OrgAPIView):
    @extend_schema(
        operation_id="seller_imports_list", responses={200: OpenApiResponse(description="Imports")}
    )
    def get(self, request):
        ctx = seller_imports_ctx(self)
        qs = ImportBatch.objects.filter(seller=ctx.organization).order_by("-created_at", "id")
        return self.paginate(
            qs, lambda b: {k: v for k, v in imports.batch_data(b).items() if k not in ("rows", "errors")}
        )

    @extend_schema(
        request={
            "multipart/form-data": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "format": "binary"},
                    "import_id": {"type": "string"},
                },
            }
        },
        responses={201: OpenApiResponse(description="Aperçu")},
    )
    def post(self, request):
        ctx = seller_imports_ctx(self)
        f = request.FILES.get("file")
        if not f:
            raise invalid("FILE_REQUIRED", "Fichier manquant.")
        batch, created = imports.create_preview(
            seller=ctx.organization,
            actor=request.user,
            uploaded=f,
            client_import_id=request.data.get("import_id", ""),
        )
        return Response(imports.batch_data(batch), status=201 if created else 200)


class ImportDetailView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Aperçu")})
    def get(self, request, batch_id):
        ctx = seller_imports_ctx(self)
        b = ImportBatch.objects.filter(seller=ctx.organization, pk=batch_id).first()
        if not b:
            raise not_found()
        return Response(imports.batch_data(b))


class ImportConfirmView(OrgAPIView):
    @extend_schema(request=None, responses={200: OpenApiResponse(description="Import appliqué")})
    def post(self, request, batch_id):
        ctx = seller_imports_ctx(self)
        try:
            batch, _ = imports.confirm(seller=ctx.organization, actor=request.user, batch_id=batch_id)
        except BusinessError as exc:
            if exc.code == "IMPORT_CONFLICT":
                ImportBatch.objects.filter(pk=batch_id, seller=ctx.organization, status="PREVIEW").update(
                    status="CONFLICT"
                )
            raise
        return Response(imports.batch_data(batch))


class ImportErrorsFileView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="CSV des erreurs")})
    def get(self, request, batch_id):
        ctx = seller_imports_ctx(self)
        b = ImportBatch.objects.filter(seller=ctx.organization, pk=batch_id).first()
        if not b:
            raise not_found()
        return csv_response(
            f"erreurs-import-{b.client_import_id[:12]}.csv",
            ["ligne", "sku", "colonne", "code", "message", "valeur"],
            [[e["line"], e["sku"], e["column"], e["code"], e["message"], e["value"]] for e in b.errors],
        )


class ImportTemplateView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Modèle CSV ou XLSX")})
    def get(self, request, fmt):
        seller_imports_ctx(self)
        if fmt == "csv":
            return csv_response("modele-catalogue-stocklink.csv", imports.COLUMNS, imports.template_rows())
        if fmt == "xlsx":
            from openpyxl import Workbook

            wb = Workbook()
            ws = wb.active
            ws.title = "catalogue"
            ws.append(imports.COLUMNS)
            for row in imports.template_rows():
                ws.append(row)
            for col in ("A", "B"):  # identifiers as text: keep leading zeros
                for cell in ws[col]:
                    cell.number_format = "@"
            buf = io.BytesIO()
            wb.save(buf)
            resp = HttpResponse(
                buf.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = 'attachment; filename="modele-catalogue-stocklink.xlsx"'
            return resp
        raise not_found()


class OfferExportView(OrgAPIView):
    @extend_schema(responses={200: OpenApiResponse(description="Export CSV du catalogue")})
    def get(self, request):
        ctx = seller_imports_ctx(self)
        return csv_response("catalogue-stocklink.csv", imports.COLUMNS, imports.export_rows(ctx.organization))


_ = neutralize
