from django.core.management.base import BaseCommand

from .seed_retirement import reset_demo, seed_case


class Command(BaseCommand):
    help = "Create the isolated synthetic demo case, or reset only that case."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Recreate the synthetic demo without touching user cases.")

    def handle(self, *args, **options):
        case = reset_demo() if options["reset"] else seed_case()
        self.stdout.write(self.style.SUCCESS(f"Demo case ready: {case.id}"))
