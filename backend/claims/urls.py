from django.urls import path

from .api import ClaimExportView, ClaimView, DemoCorrectionView, DemoResetView, DemoStartView, DocumentConfirmView, DocumentUploadView

urlpatterns = [
    path("demo/start/", DemoStartView.as_view(), name="demo_start"),
    path("demo/reset/", DemoResetView.as_view(), name="demo_reset"),
    path("demo/correct-service/", DemoCorrectionView.as_view(), name="demo_correct_service"),
    path("claims/<uuid:claim_id>/", ClaimView.as_view(), name="claim_detail"),
    path("claims/<uuid:claim_id>/export/", ClaimExportView.as_view(), name="claim_export"),
    path("documents/upload/", DocumentUploadView.as_view(), name="document_upload"),
    path("documents/<uuid:document_id>/confirm/", DocumentConfirmView.as_view(), name="document_confirm"),
]
