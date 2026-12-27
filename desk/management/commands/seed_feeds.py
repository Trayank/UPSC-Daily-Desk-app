"""Seed official UPSC RSS feed sources idempotently."""
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from desk.models import FeedSource

OFFICIAL_FEEDS = [
    {
        "name": "PIB Press Releases",
        "rss_url": "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=1",
        "category": FeedSource.Category.GOVERNMENT,
    },
    {
        "name": "RBI Press Releases",
        "rss_url": "https://rbi.org.in/pressreleases_rss.xml",
        "category": FeedSource.Category.ECONOMY,
    },
    {
        "name": "The Hindu (Main)",
        "rss_url": "https://www.thehindu.com/feeder/default.rss",
        "category": FeedSource.Category.NEWSPAPER,
    },
    {
        "name": "The Hindu (National)",
        "rss_url": "https://www.thehindu.com/news/national/feeder/default.rss",
        "category": FeedSource.Category.NEWSPAPER,
    },
    {
        "name": "The Hindu (Editorial)",
        "rss_url": "https://www.thehindu.com/opinion/editorial/feeder/default.rss",
        "category": FeedSource.Category.NEWSPAPER,
    },
    {
        "name": "The Indian Express (Explained)",
        "rss_url": "https://indianexpress.com/section/explained/feed/",
        "category": FeedSource.Category.NEWSPAPER,
    },
]


class Command(BaseCommand):
    help = "Seed the official UPSC RSS feed sources (idempotent)."

    def handle(self, *args, **options) -> None:
        created_count = 0
        existing_count = 0
        for item in OFFICIAL_FEEDS:
            _, created = FeedSource.objects.get_or_create(
                rss_url=item["rss_url"],
                defaults={
                    "name": item["name"],
                    "slug": slugify(item["name"]),
                    "category": item["category"],
                    "is_active": True,
                },
            )
            if created:
                created_count += 1
                self.stdout.write(self.style.SUCCESS(f"Added: {item['name']}"))
            else:
                existing_count += 1
                self.stdout.write(f"Exists: {item['name']}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed complete: {created_count} created, {existing_count} already present."
            )
        )
