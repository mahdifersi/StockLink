from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.common.context import IsPlatformAdmin, OrgHeaderMatches, resolve_context


class OrgAPIView(APIView):
    """Authenticated view bound to the verified active organization."""

    permission_classes = [IsAuthenticated, OrgHeaderMatches]

    @property
    def ctx(self):
        return resolve_context(self.request)

    def paginate(self, queryset, serialize):
        from apps.common.pagination import StandardPagination

        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, self.request, view=self)
        return paginator.get_paginated_response([serialize(o) for o in page])


class AdminAPIView(OrgAPIView):
    permission_classes = [IsAuthenticated, IsPlatformAdmin]
