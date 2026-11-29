from django.urls import include, path, re_path

from .views import case_snapshot, health

urlpatterns = [
    path("health/", health, name="health"),
    re_path(r"^case/?$", case_snapshot, name="case-snapshot"),
    path("voice/", include("voice.urls")),
    path("conversation/", include("conversation.urls")),
]
