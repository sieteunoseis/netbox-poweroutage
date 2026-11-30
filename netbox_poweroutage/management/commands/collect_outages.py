import json

from django.core.management.base import BaseCommand

from netbox_poweroutage.collector import run_collection


class Command(BaseCommand):
    help = "Collect power outages from all enabled sources now"

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Ignore per-source poll intervals")

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(run_collection(force=options["force"]), indent=2, default=str))
