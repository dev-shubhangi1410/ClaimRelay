from django.urls import re_path

from .views import synthesize_view, transcribe_view

urlpatterns = [
    re_path(r"^transcribe/?$", transcribe_view, name="voice-transcribe"),
    re_path(r"^synthesize/?$", synthesize_view, name="voice-synthesize"),
]
