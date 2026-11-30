"""Scheduled collector (NetBox system job)."""

from django.conf import settings
from netbox.jobs import JobRunner, system_job

from .collector import run_collection

INTERVAL = int(settings.PLUGINS_CONFIG.get("netbox_poweroutage", {}).get("collect_interval_minutes", 5))


@system_job(interval=INTERVAL)
class CollectOutagesJob(JobRunner):
    class Meta:
        name = "Collect power outages"

    def run(self, *args, **kwargs):
        summary = run_collection(force=kwargs.get("force", False), logger=self.logger)
        self.logger.info("Collection summary: %s", summary)
