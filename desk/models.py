"""Database models for UPSC Daily Desk."""
from django.conf import settings
from django.db import models
from django.utils import timezone

from desk.upsc_tags import normalize_gs_tags
from desk.utils import canonicalize_url, compute_url_hash, strip_html_and_truncate, to_ist_date


class FeedSource(models.Model):
    """Official RSS/Atom feed source or manual category."""

    class Category(models.TextChoices):
        GOVERNMENT = "Government", "Government"
        NEWSPAPER = "Newspaper", "Newspaper"
        ECONOMY = "Economy", "Economy"
        MANUAL = "Manual", "Manual"

    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=160, unique=True)
    rss_url = models.URLField(max_length=500, unique=True)
    category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.NEWSPAPER,
    )
    is_active = models.BooleanField(default=True)
    etag = models.CharField(max_length=255, blank=True, default="")
    last_modified = models.CharField(max_length=255, blank=True, default="")
    last_fetched_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["category", "name"]
        verbose_name = "Feed Source"
        verbose_name_plural = "Feed Sources"

    def __str__(self) -> str:
        return f"{self.name} ({self.category})"


class Article(models.Model):
    """Aggregated RSS article or manually shared group link."""

    source = models.ForeignKey(
        FeedSource,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="articles",
    )
    manual_source_name = models.CharField(max_length=150, blank=True, default="")
    title = models.CharField(max_length=500)
    url = models.URLField(max_length=1000, unique=True)
    url_hash = models.CharField(max_length=64, unique=True, db_index=True)
    summary = models.TextField(blank=True, default="")
    published_at = models.DateTimeField(db_index=True, default=timezone.now)
    digest_date = models.DateField(db_index=True)
    gs_tags = models.JSONField(default=list, blank=True)
    is_manual = models.BooleanField(default=False)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="added_articles",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at", "-id"]
        indexes = [
            models.Index(fields=["digest_date", "-published_at"]),
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def display_source(self) -> str:
        if self.source:
            return self.source.name
        return self.manual_source_name or "Group Link"

    @property
    def source_category(self) -> str:
        if self.source:
            return self.source.category
        return FeedSource.Category.MANUAL

    def save(self, *args, **kwargs) -> None:
        if self.url:
            self.url = canonicalize_url(self.url) or self.url.strip()
        if not self.url_hash and self.url:
            self.url_hash = compute_url_hash(self.url)
        if not self.published_at:
            self.published_at = timezone.now()
        if not self.digest_date:
            self.digest_date = to_ist_date(self.published_at)
        if self.summary:
            self.summary = strip_html_and_truncate(self.summary, max_length=400)
        self.gs_tags = normalize_gs_tags(self.gs_tags)
        super().save(*args, **kwargs)


class UserArticleState(models.Model):
    """Per-user read & bookmark state for an article."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="article_states",
    )
    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="user_states",
    )
    is_read = models.BooleanField(default=False)
    is_bookmarked = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "article"],
                name="unique_user_article_state",
            )
        ]
        verbose_name = "User Article State"
        verbose_name_plural = "User Article States"

    def __str__(self) -> str:
        return f"{self.user} -> {self.article_id} (read={self.is_read}, bookmarked={self.is_bookmarked})"


class GroupNote(models.Model):
    """Collaborative study note attached to an article."""

    class NoteType(models.TextChoices):
        PRELIMS = "PRELIMS", "Prelims"
        MAINS = "MAINS", "Mains"
        DOUBT = "DOUBT", "Doubt"

    article = models.ForeignKey(
        Article,
        on_delete=models.CASCADE,
        related_name="notes",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_notes",
    )
    note_type = models.CharField(
        max_length=16,
        choices=NoteType.choices,
        default=NoteType.PRELIMS,
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Group Note"
        verbose_name_plural = "Group Notes"

    def __str__(self) -> str:
        return f"[{self.note_type}] {self.author} on #{self.article_id}"
