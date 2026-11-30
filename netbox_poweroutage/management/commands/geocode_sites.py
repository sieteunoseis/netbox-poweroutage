from django.core.management.base import BaseCommand

from netbox_poweroutage.geocode import run_geocode


class Command(BaseCommand):
    help = "Geocode site physical addresses into latitude/longitude and county (dry run unless --apply)"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write coordinates and county to the sites")
        parser.add_argument("--overwrite", action="store_true", help="Also re-geocode sites that have coordinates")

    def handle(self, *args, **options):
        r = run_geocode(apply=options["apply"], overwrite=options["overwrite"])
        mode = "APPLIED" if r["applied"] else "DRY RUN (use --apply to write)"
        self.stdout.write(
            f"{mode}: matched {len(r['matched'])}, unmatched {len(r['unmatched'])}, "
            f"skipped {len(r['skipped'])}, errors {len(r['errors'])}, "
            f"already had coordinates {r['already_had_coords']}, counties added {len(r['counties_added'])}"
        )
        by_source = {}
        for *_, res in r["matched"]:
            by_source[res.source] = by_source.get(res.source, 0) + 1
        self.stdout.write(f"Matched by source: {by_source}")
        for _, name, addr in r["unmatched"]:
            self.stdout.write(f"UNMATCHED  {name}: {addr!r}")
        for _, name, addr, reason in r["skipped"]:
            self.stdout.write(f"SKIPPED    {name}: {addr!r} ({reason})")
        for _, name, addr, err in r["errors"]:
            self.stdout.write(f"ERROR      {name}: {addr!r} ({err})")
