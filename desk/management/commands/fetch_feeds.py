"""Fetch all active UPSC RSS feeds and store deduplicated articles."""
from django.core.management.base import BaseCommand

from desk.services.fetcher import fetch_all_feeds


class Command(BaseCommand):
    help = "Fetch active RSS feeds, auto-tag UPSC GS topics, and save new articles."

    def handle(self, *args, **options) -> None:
        stats = fetch_all_feeds()
        self.stdout.write(
            self.style.SUCCESS(
                f"Fetch finished — fetched={stats.fetched}, added={stats.added}, "
                f"skipped={stats.skipped}, errors={stats.errors}"
            )
        )
