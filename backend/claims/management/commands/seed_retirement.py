from datetime import date
from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from claims.documents import reconcile_name_documents
from claims.eligibility import EPF_FORM_19, EPS_SCHEME
from claims.models import Case, Claim, Document, TimelineEvent, UserProfile
from claims.planning import recompute_case


def make_synthetic_pdf(title: str, lines: list[str]) -> bytes:
    stream = BytesIO()
    page = canvas.Canvas(stream, pagesize=letter)
    page.setTitle(title)
    page.setFont("Helvetica-Bold", 16)
    page.drawString(60, 735, title)
    page.setFont("Helvetica", 11)
    y = 690
    for line in lines:
        page.drawString(60, y, line)
        y -= 24
    page.setFont("Helvetica-Oblique", 9)
    page.drawString(60, 60, "SYNTHETIC DEMO DOCUMENT — no real person or account")
    page.save()
    return stream.getvalue()


def seeded_fields(entries: dict[str, tuple[str, str]]) -> dict:
    return {
        key: {
            "value": value,
            "page": 1,
            "evidence_quote": quote,
            "confidence": 1.0,
            "source": "synthetic_seed",
        }
        for key, (value, quote) in entries.items()
    }


@transaction.atomic
def seed_case(demo_key: str = "retirement") -> Case:
    existing = Case.objects.select_related("profile").filter(demo_key=demo_key).first()
    if existing:
        return existing

    profile = UserProfile.objects.create(
        display_name="Arjun Kumar",
        preferred_language="en",
        confirmed_facts={
            "full_name": "Arjun Kumar",
            "age_years": 60,
            "eligible_service_years": 28,
            "eps_eligible_service_years": 28,
            "retirement_date": "2025-10-31",
            "retirement_reason": "superannuation",
            "left_service": True,
        },
    )
    case = Case.objects.create(
        profile=profile,
        event_type=Case.EventType.RETIREMENT,
        demo_key=demo_key,
        facts={"event_date": "2025-10-31", "scenario": "synthetic_retirement"},
    )

    claim_data = [
        (
            Claim.Entitlement.EPF_SETTLEMENT,
            "EPF final settlement",
            [EPF_FORM_19],
        ),
        (
            Claim.Entitlement.EPS_PENSION,
            "EPS monthly pension",
            [EPS_SCHEME],
        ),
    ]
    claims = []
    for code, title, sources in claim_data:
        claim, _ = Claim.objects.get_or_create(
            case=case,
            entitlement_code=code,
            defaults={
                "display_title": title,
                "official_sources": sources,
                "eligibility_status": Claim.Eligibility.POTENTIAL,
                "lifecycle_status": Claim.Status.DISCOVERED,
            },
        )
        claims.append(claim)

    documents = [
        {
            "filename": "synthetic_identity_proof.pdf",
            "document_type": Document.DocumentType.IDENTITY_PROOF,
            "title": "Synthetic Identity Proof",
            "lines": ["Name: Arjun Kumar", "Date of birth: 1966-04-12", "Document ref: DEMO-ID-1001"],
            "fields": seeded_fields(
                {
                    "full_name": ("Arjun Kumar", "Name: Arjun Kumar"),
                    "date_of_birth": ("1966-04-12", "Date of birth: 1966-04-12"),
                }
            ),
        },
        {
            "filename": "synthetic_epf_service_record.pdf",
            "document_type": Document.DocumentType.SERVICE_RECORD,
            "title": "Synthetic EPF Service Record",
            "lines": ["Name: Arjun R. Kumar", "Employer: Northstar Manufacturing", "EPS eligible service: 28 years", "Member ref: DEMO-PF-4421"],
            "fields": seeded_fields(
                {
                    "full_name": ("Arjun R. Kumar", "Name: Arjun R. Kumar"),
                    "employer_name": ("Northstar Manufacturing", "Employer: Northstar Manufacturing"),
                    "eps_eligible_service_years": ("28", "EPS eligible service: 28 years"),
                }
            ),
        },
        {
            "filename": "synthetic_retirement_order.pdf",
            "document_type": Document.DocumentType.RETIREMENT_ORDER,
            "title": "Synthetic Retirement Order",
            "lines": ["Name: Arjun Kumar", "Retirement date: 2025-10-31", "Reason: Superannuation"],
            "fields": seeded_fields(
                {
                    "full_name": ("Arjun Kumar", "Name: Arjun Kumar"),
                    "retirement_date": ("2025-10-31", "Retirement date: 2025-10-31"),
                }
            ),
        },
    ]
    for item in documents:
        if Document.objects.filter(case=case, original_filename=item["filename"]).exists():
            continue
        document = Document(
            case=case,
            document_type=item["document_type"],
            original_filename=item["filename"],
            mime_type="application/pdf",
            size_bytes=0,
            status=Document.Status.VERIFIED,
            extraction_provider="synthetic_seed",
            extracted_fields=item["fields"],
        )
        pdf = make_synthetic_pdf(item["title"], item["lines"])
        document.file.save(item["filename"], ContentFile(pdf), save=False)
        document.size_bytes = len(pdf)
        document.save()

    TimelineEvent.objects.create(
        case=case,
        event_type="case_created",
        summary="Synthetic demo retirement case created with EPF and EPS claims.",
        source="demo_seed",
        metadata={"claim_count": len(claims)},
    )
    TimelineEvent.objects.create(
        case=case,
        event_type="eligibility_screened",
        summary="EPF settlement and EPS pension were screened as potentially eligible from synthetic facts; no institution made a decision.",
        source="demo_seed",
    )

    reconcile_name_documents(case)
    recompute_case(case)
    case.version = max(case.version, 1)
    case.save(update_fields=["version", "updated_at"])
    return case


def create_demo_case() -> Case:
    """Give each explorer an independent copy of the synthetic case."""
    return seed_case(demo_key=f"visitor-{uuid4().hex[:24]}")


@transaction.atomic
def reset_demo(case: Case | None = None) -> Case:
    demo_key = case.demo_key if case is not None else "retirement"
    if not demo_key:
        raise ValueError("Only a demo case can be reset.")
    existing = Case.objects.select_related("profile").filter(demo_key=demo_key).first()
    if existing:
        profile = existing.profile
        existing.delete()
        if not profile.cases.exists():
            profile.delete()
    return seed_case(demo_key=demo_key)


@transaction.atomic
def apply_demo_correction(case: Case) -> Case:
    if not case.demo_key:
        raise ValueError("Only the synthetic demo case can use this action.")
    filename = "synthetic_corrected_service_record.pdf"
    if case.documents.filter(original_filename=filename).exists():
        return case
    fields = seeded_fields({
        "full_name": ("Arjun Kumar", "Name: Arjun Kumar"),
        "eps_eligible_service_years": ("28", "EPS eligible service: 28 years"),
    })
    content = make_synthetic_pdf("Synthetic corrected service record", ["Name: Arjun Kumar", "EPS eligible service: 28 years"])
    document = Document(
        case=case, document_type=Document.DocumentType.SERVICE_RECORD,
        original_filename=filename, mime_type="application/pdf", size_bytes=len(content),
        status=Document.Status.VERIFIED, extraction_provider="synthetic_seed",
        extracted_fields=fields,
    )
    document.file.save(filename, ContentFile(content), save=False)
    document.save()
    reconcile_name_documents(case, latest_document=document, confirmed=True)
    recompute_case(case)
    case.version += 1
    case.save(update_fields=["version", "updated_at"])
    return case


class Command(BaseCommand):
    help = "Create or refresh an optional synthetic retirement test case."

    def handle(self, *args, **options):
        case = seed_case()
        self.stdout.write(self.style.SUCCESS(f"Synthetic retirement case ready: {case.id}"))
        self.stdout.write(f"Case access token: {case.access_token}")
