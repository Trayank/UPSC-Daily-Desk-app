"""Tests for UPSC Daily Desk models, feed fetcher, auth, views, and cron API."""
import json
from datetime import date, datetime, timezone
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from desk.models import Article, FeedSource, GroupNote, UserArticleState
from desk.upsc_tags import auto_tag_text
from desk.utils import canonicalize_url, strip_html_and_truncate, to_ist_date

User = get_user_model()

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8" ?>
<rss version="2.0">
  <channel>
    <title>PIB Press Releases</title>
    <item>
      <title>RBI Monetary Policy Committee holds repo rate steady amid inflation watch</title>
      <link>https://pib.gov.in/PressReleasePage.aspx?PRID=12345&amp;utm_source=rss</link>
      <description>&lt;p&gt;The &lt;strong&gt;Reserve Bank&lt;/strong&gt; reviewed CPI inflation and GDP growth.&lt;/p&gt;</description>
      <pubDate>Sat, 26 Dec 2026 20:00:00 GMT</pubDate>
    </item>
    <item>
      <title>ISRO launches new earth observation satellite for wetland monitoring</title>
      <link>https://pib.gov.in/PressReleasePage.aspx?PRID=99999</link>
      <description>Monitoring Ramsar wetlands and biodiversity via space tech.</description>
      <pubDate>Sat, 26 Dec 2026 10:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>
"""


class UtilityAndTaggerTests(TestCase):
    def test_strip_html_and_truncate(self):
        raw = "<p>Hello <b>UPSC</b> &amp; India<script>alert(1)</script> world.</p>"
        self.assertEqual(strip_html_and_truncate(raw, 400), "Hello UPSC & India world.")

        long_text = "word " * 100
        truncated = strip_html_and_truncate(long_text, max_length=50)
        self.assertLessEqual(len(truncated), 50)
        self.assertTrue(truncated.endswith("…"))

    def test_canonicalize_url_removes_tracking_params(self):
        url = "HTTPS://Example.COM/news/policy/?utm_source=rss&id=42&fbclid=abc#top"
        self.assertEqual(canonicalize_url(url), "https://example.com/news/policy?id=42")

    def test_ist_date_conversion_across_midnight(self):
        # 20:00 UTC on Dec 26 is 01:30 IST on Dec 27
        dt = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)
        self.assertEqual(to_ist_date(dt), date(2026, 12, 27))

    def test_auto_tagger_assigns_expected_tags(self):
        tags = auto_tag_text(
            "ISRO satellite tracks Ramsar wetland biodiversity",
            "Joint bilateral summit with UN agencies on climate change.",
        )
        self.assertIn("Science & Tech", tags)
        self.assertIn("Environment", tags)
        self.assertIn("IR", tags)


class SeedAndFetchCommandTests(TestCase):
    def test_seed_feeds_is_idempotent(self):
        call_command("seed_feeds")
        self.assertEqual(FeedSource.objects.count(), 6)
        call_command("seed_feeds")
        self.assertEqual(FeedSource.objects.count(), 6)

    @patch("desk.services.fetcher.requests.Session.get")
    def test_fetch_feeds_handles_success_304_timeout_and_malformed_xml(self, mock_get):
        s1 = FeedSource.objects.create(
            name="PIB",
            slug="pib",
            rss_url="https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=1",
            category=FeedSource.Category.GOVERNMENT,
        )
        s2 = FeedSource.objects.create(
            name="RBI",
            slug="rbi",
            rss_url="https://rbi.org.in/pressreleases_rss.xml",
            category=FeedSource.Category.ECONOMY,
            etag='"abc"',
        )
        s3 = FeedSource.objects.create(
            name="Timeout Feed",
            slug="timeout-feed",
            rss_url="https://example.com/timeout.rss",
            category=FeedSource.Category.NEWSPAPER,
        )
        s4 = FeedSource.objects.create(
            name="Bad XML Feed",
            slug="bad-xml",
            rss_url="https://example.com/bad.rss",
            category=FeedSource.Category.NEWSPAPER,
        )

        ok_resp = Mock(
            status_code=200,
            content=SAMPLE_RSS,
            headers={"ETag": '"new-etag"', "Last-Modified": "Sun, 27 Dec 2026 00:00:00 GMT"},
        )
        not_mod_resp = Mock(status_code=304, content=b"", headers={})
        bad_xml_resp = Mock(status_code=200, content=b"<not><valid xml", headers={})

        def side_effect(url, **kwargs):
            if url == s1.rss_url:
                return ok_resp
            if url == s2.rss_url:
                return not_mod_resp
            if url == s3.rss_url:
                raise requests.Timeout("timed out")
            return bad_xml_resp

        mock_get.side_effect = side_effect

        call_command("fetch_feeds")

        self.assertEqual(Article.objects.count(), 2)
        s1.refresh_from_db()
        self.assertEqual(s1.etag, '"new-etag"')
        self.assertIsNotNone(s1.last_fetched_at)

        first = Article.objects.get(url="https://pib.gov.in/PressReleasePage.aspx?PRID=12345")
        self.assertEqual(first.digest_date, date(2026, 12, 27))
        self.assertIn("Economy", first.gs_tags)
        self.assertEqual(
            first.summary,
            "The Reserve Bank reviewed CPI inflation and GDP growth.",
        )

        # Re-running with same feed skips duplicates cleanly
        call_command("fetch_feeds")
        self.assertEqual(Article.objects.count(), 2)


class AuthAndCronTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="aspirant1", password="StrongPassword!123")
        self.other = User.objects.create_user(username="aspirant2", password="StrongPassword!123")
        self.article = Article.objects.create(
            manual_source_name="PRS India",
            title="Parliamentary Standing Committee Report on Digital Competition",
            url="https://prsindia.org/billtrack/digital-competition",
            digest_date=date(2026, 12, 27),
            gs_tags=["GS2", "Economy"],
            is_manual=True,
            added_by=self.user,
        )

    def test_private_routes_redirect_unauthenticated_users_to_login(self):
        for route in [
            reverse("daily_digest"),
            reverse("revision_vault"),
            reverse("add_manual_article"),
        ]:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(reverse("login"), resp["Location"])

        api_resp = self.client.post(reverse("toggle_read_api", args=[self.article.id]))
        self.assertEqual(api_resp.status_code, 302)
        self.assertIn(reverse("login"), api_resp["Location"])

    @override_settings(GROUP_INVITE_CODE="")
    def test_signup_disabled_when_invite_code_unset(self):
        resp = self.client.post(
            reverse("signup"),
            {
                "username": "newbie",
                "invite_code": "anything",
                "password1": "StrongPassword!123",
                "password2": "StrongPassword!123",
            },
        )
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    @override_settings(GROUP_INVITE_CODE="LBSNAA-2026")
    def test_signup_requires_valid_invite_code(self):
        bad_resp = self.client.post(
            reverse("signup"),
            {
                "username": "newbie",
                "invite_code": "WRONG",
                "password1": "StrongPassword!123",
                "password2": "StrongPassword!123",
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertFalse(User.objects.filter(username="newbie").exists())

        good_resp = self.client.post(
            reverse("signup"),
            {
                "username": "newbie",
                "invite_code": "LBSNAA-2026",
                "password1": "StrongPassword!123",
                "password2": "StrongPassword!123",
            },
        )
        self.assertRedirects(good_resp, reverse("daily_digest"))
        self.assertTrue(User.objects.filter(username="newbie").exists())

    @override_settings(CRON_SECRET="super-secret-cron-token")
    @patch("desk.views.fetch_all_feeds")
    def test_cron_endpoint_bearer_protection(self, mock_fetch):
        mock_fetch.return_value.to_dict.return_value = {
            "fetched": 6,
            "added": 4,
            "skipped": 10,
            "errors": 0,
        }
        url = reverse("cron_fetch_feeds")

        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 401)
        self.assertEqual(
            self.client.post(url, HTTP_AUTHORIZATION="Bearer wrong").status_code,
            401,
        )

        ok_resp = self.client.post(
            url, HTTP_AUTHORIZATION="Bearer super-secret-cron-token"
        )
        self.assertEqual(ok_resp.status_code, 200)
        data = ok_resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["added"], 4)

    def test_authenticated_digest_vault_manual_add_and_ajax_workflows(self):
        self.client.force_login(self.user)

        # Daily digest loads and filters (articles & categories view)
        digest_resp = self.client.get(
            reverse("daily_digest"), {"date": "2026-12-27", "tag": "GS2"}
        )
        self.assertEqual(digest_resp.status_code, 200)
        self.assertContains(digest_resp, self.article.title)

        categories_resp = self.client.get(
            reverse("daily_digest"), {"date": "2026-12-27", "view": "categories"}
        )
        self.assertEqual(categories_resp.status_code, 200)
        self.assertContains(categories_resp, self.article.title)

        # Toggle read & bookmark via AJAX
        read_resp = self.client.post(reverse("toggle_read_api", args=[self.article.id]))
        self.assertEqual(read_resp.status_code, 200)
        self.assertTrue(read_resp.json()["is_read"])

        bm_resp = self.client.post(reverse("toggle_bookmark_api", args=[self.article.id]))
        self.assertEqual(bm_resp.status_code, 200)
        self.assertTrue(bm_resp.json()["is_bookmarked"])

        # Update GS tags via AJAX
        tags_resp = self.client.post(
            reverse("update_tags_api", args=[self.article.id]),
            data=json.dumps({"gs_tags": ["GS2", "Prelims"]}),
            content_type="application/json",
        )
        self.assertEqual(tags_resp.status_code, 200)
        self.assertEqual(tags_resp.json()["gs_tags"], ["GS2", "Prelims"])

        # Add & delete note permissions
        note_resp = self.client.post(
            reverse("add_note_api", args=[self.article.id]),
            data=json.dumps({"note_type": "MAINS", "body": "Useful for GS2 regulation."}),
            content_type="application/json",
        )
        self.assertEqual(note_resp.status_code, 201)
        note_id = note_resp.json()["note"]["id"]

        # Revision vault shows bookmarked & noted tabs
        vault_bm = self.client.get(reverse("revision_vault"), {"tab": "bookmarks"})
        self.assertContains(vault_bm, self.article.title)
        vault_notes = self.client.get(reverse("revision_vault"), {"tab": "notes"})
        self.assertContains(vault_notes, "Useful for GS2 regulation.")

        # Another user cannot delete author's note
        self.client.force_login(self.other)
        forbidden = self.client.post(reverse("delete_note_api", args=[note_id]))
        self.assertEqual(forbidden.status_code, 403)

        # Author can delete own note
        self.client.force_login(self.user)
        deleted = self.client.post(reverse("delete_note_api", args=[note_id]))
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(GroupNote.objects.count(), 0)

        # Manual group link submission
        add_resp = self.client.post(
            reverse("add_manual_article"),
            {
                "url": "https://downtoearth.org.in/climate/wetlands-2026",
                "title": "State of India's Wetlands 2026",
                "manual_source_name": "Down To Earth",
                "digest_date": "2026-12-27",
                "gs_tags": ["Environment"],
                "note_type": "PRELIMS",
                "note_body": "Check Ramsar site count.",
            },
        )
        self.assertEqual(add_resp.status_code, 302)
        created = Article.objects.get(url="https://downtoearth.org.in/climate/wetlands-2026")
        self.assertTrue(created.is_manual)
        self.assertEqual(created.notes.count(), 1)
