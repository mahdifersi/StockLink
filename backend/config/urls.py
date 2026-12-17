from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

from apps.common import health

urlpatterns = [
    path("api/v1/health/live", health.live),
    path("api/v1/health/ready", health.ready),
    path("api/v1/schema", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/", include("config.api_urls")),
]
