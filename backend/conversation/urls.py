from django.urls import re_path

from .views import conversation_turn_view

urlpatterns = [
    re_path(r"^turn/?$", conversation_turn_view, name="conversation-turn"),
]
