"""Django Admin configuration for UPSC Daily Desk."""
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from desk.models import Article, FeedSource, GroupNote, UserArticleState

User = get_user_model()


@admin.register(FeedSource)
class FeedSourceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "is_active",
        "last_fetched_at",
        "rss_url",
    )
    list_filter = ("category", "is_active")
    search_fields = ("name", "slug", "rss_url")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("etag", "last_modified", "last_fetched_at")


class GroupNoteInline(admin.TabularInline):
    model = GroupNote
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "display_source",
        "digest_date",
        "published_at",
        "is_manual",
        "added_by",
    )
    list_filter = ("digest_date", "is_manual", "source")
    search_fields = ("title", "url", "summary", "manual_source_name")
    date_hierarchy = "digest_date"
    readonly_fields = ("url_hash", "created_at")
    inlines = [GroupNoteInline]


@admin.register(UserArticleState)
class UserArticleStateAdmin(admin.ModelAdmin):
    list_display = ("user", "article", "is_read", "is_bookmarked", "updated_at")
    list_filter = ("is_read", "is_bookmarked", "user")
    search_fields = ("user__username", "article__title")
    readonly_fields = ("updated_at",)


@admin.register(GroupNote)
class GroupNoteAdmin(admin.ModelAdmin):
    list_display = ("note_type", "author", "article", "created_at")
    list_filter = ("note_type", "created_at", "author")
    search_fields = ("body", "article__title", "author__username")
    readonly_fields = ("created_at",)


if admin.site.is_registered(User):
    admin.site.unregister(User)


@admin.register(User)
class StudyGroupUserAdmin(BaseUserAdmin):
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "is_active",
        "is_staff",
        "date_joined",
    )
    list_filter = ("is_active", "is_staff", "is_superuser")
