from django.urls import path

from .api import ClaimExportView, ClaimView, DocumentConfirmView, DocumentUploadView

urlpatterns = [
    path("claims/<uuid:claim_id>/", ClaimView.as_view(), name="claim_detail"),
    path("claims/<uuid:claim_id>/export/", ClaimExportView.as_view(), name="claim_export"),
    path("documents/upload/", DocumentUploadView.as_view(), name="document_upload"),
    path("documents/<uuid:document_id>/confirm/", DocumentConfirmView.as_view(), name="document_confirm"),
]
