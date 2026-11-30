from io import BytesIO
from uuid import UUID, uuid4
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .contracts import ActorContext, PrepareApplication
from .access import authorized_case_id, can_access_case
from .documents import UploadError, confirm_document, upload_document
from .domain import execute_intent
from .models import ApplicationDraft, Case, Claim, Document
from .snapshots import case_snapshot
from api.claim_adapter import display_snapshot
from .management.commands.seed_retirement import apply_demo_correction, create_demo_case, reset_demo


def _snapshot(case: Case) -> dict:
    return display_snapshot(case_snapshot(case))


def _error(code: str, message: str, http_status: int, snapshot: dict | None = None) -> Response:
    body = {"error": {"code": code, "message": message}}
    if snapshot is not None:
        body["snapshot"] = snapshot
    return Response(body, status=http_status)


def _case_from_request(request) -> Case | None:
    case_id = request.query_params.get("case_id") or request.data.get("case_id")
    if case_id and can_access_case(request, case_id):
        try:
            return Case.objects.select_related("profile").get(pk=UUID(str(case_id)))
        except (ValueError, Case.DoesNotExist):
            return None
    return None


def _safe_snapshot_document(case: Case, document: Document) -> dict:
    snapshot = _snapshot(case)
    payload = next((item for item in snapshot["documents"] if item["id"] == str(document.id)), None)
    return payload or {"id": str(document.id), "verification_status": document.status}


def _demo_case_from_request(request) -> Case | None:
    case_id = authorized_case_id(request)
    return Case.objects.select_related("profile").filter(pk=case_id, demo_key__isnull=False).first() if case_id else None


class DemoStartView(APIView):
    def post(self, request):
        case = create_demo_case()
        return Response({"snapshot": _snapshot(case), "case_access_token": case.access_token})


class DemoResetView(APIView):
    def post(self, request):
        case = _demo_case_from_request(request)
        if case is None:
            return _error("DEMO_ACCESS_DENIED", "Open the demo case before resetting it.", 403)
        case = reset_demo(case)
        return Response({"snapshot": _snapshot(case), "case_access_token": case.access_token})


class DemoCorrectionView(APIView):
    def post(self, request):
        case = _demo_case_from_request(request)
        if case is None:
            return _error("DEMO_ACCESS_DENIED", "Open the demo case before using a simulated correction.", 403)
        apply_demo_correction(case)
        return Response({"snapshot": _snapshot(case)})


class ClaimView(APIView):
    def get(self, request, claim_id):
        case_id = authorized_case_id(request)
        if not case_id:
            return _error("CASE_ACCESS_DENIED", "This case access token is missing or invalid.", 403)
        claim = get_object_or_404(Claim.objects.select_related("case", "case__profile"), pk=claim_id, case_id=case_id)
        snapshot = _snapshot(claim.case)
        payload = next(item for item in snapshot["claims"] if item["id"] == str(claim.id))
        return Response({"claim": payload, "snapshot": snapshot})


class DocumentUploadView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request):
        case = _case_from_request(request)
        if case is None:
            return _error("CASE_ACCESS_DENIED", "This case access token is missing or invalid.", 403)
        upload = request.FILES.get("file")
        if upload is None:
            return _error("FILE_REQUIRED", "Choose a PDF, JPEG, or PNG file to upload.", 400, _snapshot(case))
        consent = str(request.data.get("external_processing_consent", "")).lower() in {"true", "1", "yes", "on"}
        try:
            document = upload_document(
                case=case,
                uploaded_file=upload,
                document_type=str(request.data.get("document_type", "")),
                external_processing_consent=consent,
            )
        except UploadError as exc:
            return _error(exc.code, exc.message, exc.status, _snapshot(case))

        if document.status == Document.Status.EXTRACTION_FAILED:
            messages = {
                "PROVIDER_UNAVAILABLE": "Document extraction API key not set. The file is retained but not processed.",
                "DOCUMENT_EXTRACTION_FAILED": "The AI providers could not extract this file. Try a clearer document.",
            }
            return _error(
                document.extraction_error,
                f"{messages.get(document.extraction_error, 'Document extraction failed.')} Document ID: {document.id}",
                503 if document.extraction_error == "PROVIDER_UNAVAILABLE" else 502,
                _snapshot(case),
            )

        return Response(
            {"document": _safe_snapshot_document(case, document), "snapshot": _snapshot(case)},
            status=status.HTTP_201_CREATED,
        )


class DocumentConfirmView(APIView):
    parser_classes = [JSONParser]

    def post(self, request, document_id):
        if request.data.get("confirm_extracted_fields") is not True:
            return _error("USER_CONFIRMATION_REQUIRED", "Review the extracted fields and explicitly confirm them.", 400)
        case_id = authorized_case_id(request)
        if not case_id:
            return _error("CASE_ACCESS_DENIED", "This case access token is missing or invalid.", 403)
        document = get_object_or_404(Document.objects.select_related("case", "case__profile"), pk=document_id, case_id=case_id)
        try:
            document = confirm_document(case=document.case, document=document)
        except UploadError as exc:
            return _error(exc.code, exc.message, exc.status, _snapshot(document.case))
        return Response({"document": _safe_snapshot_document(document.case, document), "snapshot": _snapshot(document.case)})


class ClaimExportView(APIView):
    def get(self, request, claim_id):
        case_id = authorized_case_id(request)
        if not case_id:
            return _error("CASE_ACCESS_DENIED", "This case access token is missing or invalid.", 403)
        claim = get_object_or_404(Claim.objects.select_related("case", "case__profile"), pk=claim_id, case_id=case_id)
        draft = claim.application_drafts.first()
        if draft is None:
            result = execute_intent(
                actor=ActorContext(profile_id=claim.case.profile_id),
                case_id=claim.case_id,
                command=PrepareApplication(claim_id=claim.id),
                idempotency_key=uuid4(),
                expected_case_version=None,
            )
            if result.error:
                response_status = 409 if result.error["code"] in {"CLAIM_BLOCKED", "ADDITIONAL_INFORMATION_REQUIRED"} else 422
                return _error(result.error["code"], result.error["message"], response_status, display_snapshot(result.snapshot))
            draft = get_object_or_404(ApplicationDraft, pk=result.operation["draft_id"], claim=claim)
        payload = _render_application_pdf(draft, claim)
        response = HttpResponse(payload, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="claimrelay-{claim.entitlement_code}-draft.pdf"'
        response["Cache-Control"] = "no-store"
        return response


def _render_application_pdf(draft: ApplicationDraft, claim: Claim) -> bytes:
    content = draft.content
    buffer = BytesIO()
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=0.7 * inch,
        leftMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.65 * inch,
        title=f"ClaimRelay draft — {claim.display_title}",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="BrandTitle", parent=styles["Title"], alignment=TA_CENTER, textColor=colors.HexColor("#24684f"), fontSize=19, leading=24))
    styles.add(ParagraphStyle(name="Notice", parent=styles["BodyText"], alignment=TA_CENTER, textColor=colors.HexColor("#a44733"), fontName="Helvetica-Bold", fontSize=10, leading=14))
    styles.add(ParagraphStyle(name="Cell", parent=styles["BodyText"], fontSize=9, leading=13, wordWrap="CJK"))
    story = [
        Paragraph("ClaimRelay", styles["BrandTitle"]),
        Paragraph("APPLICATION DRAFT — SIMULATED, NOT SUBMITTED", styles["Notice"]),
        Spacer(1, 18),
        Paragraph("Claim details", styles["Heading2"]),
    ]
    rows = [
        ["Entitlement", content.get("claim_title", "")],
        ["Applicant", content.get("applicant_name", "")],
        ["Retirement date", content.get("retirement_date") or "Not confirmed"],
        ["Eligible service", f"{content['eligible_service_years']} years" if content.get("eligible_service_years") is not None else "Not confirmed"],
        ["EPS eligible service", f"{content['eps_eligible_service_years']} years" if content.get("eps_eligible_service_years") is not None else "Not confirmed"],
        ["Eligibility screen", content.get("eligibility_status", "")],
        ["Screening note", content.get("eligibility_reason", "")],
    ]
    rows = [
        [label, Paragraph(escape(str(value)), styles["Cell"])]
        for label, value in rows
    ]
    table = Table(rows, colWidths=[1.6 * inch, 5.4 * inch], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef5f0")),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#355a47")),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("LEADING", (0, 0), (-1, -1), 13),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#dce7df")),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([table, Spacer(1, 18), Paragraph("Before filing", styles["Heading2"])])
    for item in content.get("missing_review", []):
        story.append(Paragraph(f"• {escape(str(item))}", styles["BodyText"]))
        story.append(Spacer(1, 5))
    story.extend([Spacer(1, 12), Paragraph("Official references", styles["Heading2"])])
    for source in content.get("official_sources", []):
        label = escape(str(source.get("title", "Official EPFO source")))
        url = str(source.get("url", ""))
        safe_href = escape(url, {"\"": "&quot;"})
        if url.startswith("https://www.epfindia.gov.in/"):
            story.append(Paragraph(f'<link href="{safe_href}" color="#24684f">{label}</link>', styles["BodyText"]))
        else:
            story.append(Paragraph(label, styles["BodyText"]))
        story.append(Spacer(1, 5))
    story.extend([
        Spacer(1, 18),
        Paragraph("This draft was generated from user-confirmed case details for review only. No claim was filed and no institution has confirmed eligibility or a benefit amount.", styles["Italic"]),
    ])
    pdf.build(story)
    return buffer.getvalue()
