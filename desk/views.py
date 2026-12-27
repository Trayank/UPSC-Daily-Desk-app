"""Views and API endpoints for UPSC Daily Desk."""
import json
import secrets
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from desk.forms import InviteSignupForm, ManualArticleForm
from desk.models import Article, FeedSource, GroupNote, UserArticleState
from desk.services.fetcher import fetch_all_feeds
from desk.upsc_tags import ALLOWED_GS_TAGS, auto_tag_text, normalize_gs_tags
from desk.utils import IST, canonicalize_url, compute_url_hash, strip_html_and_truncate


def _parse_date(raw_date: str | None) -> date | None:
    if not raw_date:
        return None
    try:
        return date.fromisoformat(raw_date.strip())
    except ValueError:
        return None


def _attach_user_states(articles: list[Article], user) -> list[Article]:
    """Attach per-user read/bookmark flags onto article objects in one query."""
    if not articles:
        return articles
    article_ids = [a.id for a in articles]
    states = {
        s.article_id: s
        for s in UserArticleState.objects.filter(user=user, article_id__in=article_ids)
    }
    for article in articles:
        state = states.get(article.id)
        article.user_is_read = bool(state and state.is_read)
        article.user_is_bookmarked = bool(state and state.is_bookmarked)
    return articles


def _filter_by_gs_tag(articles: list[Article], selected_tag: str) -> list[Article]:
    if not selected_tag or selected_tag not in ALLOWED_GS_TAGS:
        return articles
    return [a for a in articles if selected_tag in (a.gs_tags or [])]


class DeskLoginView(LoginView):
    """Invite-only login page."""

    template_name = "registration/login.html"
    redirect_authenticated_user = True


def signup_view(request: HttpRequest) -> HttpResponse:
    """Invite-code gated registration page."""
    if request.user.is_authenticated:
        return redirect("daily_digest")

    invite_enabled = bool(settings.GROUP_INVITE_CODE)
    if request.method == "POST":
        if not invite_enabled:
            messages.error(
                request,
                "Public registration is disabled. Ask an administrator for an account.",
            )
            return render(
                request,
                "registration/signup.html",
                {"form": InviteSignupForm(), "invite_enabled": False},
                status=403,
            )
        form = InviteSignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome to UPSC Daily Desk.")
            return redirect("daily_digest")
    else:
        form = InviteSignupForm()

    return render(
        request,
        "registration/signup.html",
        {"form": form, "invite_enabled": invite_enabled},
    )


@login_required
def daily_digest(request: HttpRequest) -> HttpResponse:
    """Main daily current affairs digest view."""
    today_ist = timezone.localdate()
    selected_date = _parse_date(request.GET.get("date")) or today_ist
    prev_date = selected_date - timedelta(days=1)
    next_date = selected_date + timedelta(days=1)

    search_query = (request.GET.get("q") or "").strip()
    selected_source = (request.GET.get("source") or "").strip()
    selected_tag = (request.GET.get("tag") or "").strip()
    status_param = (request.GET.get("status") or "").strip().lower()
    unread_only = status_param == "unread" or request.GET.get("unread") in {"1", "true", "on"}
    bookmarked_only = status_param == "bookmarked" or request.GET.get("bookmarked") in {"1", "true", "on"}
    if unread_only:
        status_filter = "unread"
    elif bookmarked_only:
        status_filter = "bookmarked"
    else:
        status_filter = "all"

    active_view = request.GET.get("view", "articles").strip().lower()
    if active_view not in {"articles", "categories"}:
        active_view = "articles"

    base_day_qs = Article.objects.filter(digest_date=selected_date)

    # Summary strip metrics for the selected date (across all items for that day)
    total_today = base_day_qs.count()
    read_today = UserArticleState.objects.filter(
        user=request.user,
        article__digest_date=selected_date,
        is_read=True,
    ).count()
    notes_today = GroupNote.objects.filter(article__digest_date=selected_date).count()
    read_pct = int(round((read_today / total_today) * 100)) if total_today else 0

    qs = (
        base_day_qs.select_related("source", "added_by")
        .prefetch_related("notes__author")
        .order_by("-published_at", "-id")
    )

    if search_query:
        qs = qs.filter(
            Q(title__icontains=search_query)
            | Q(summary__icontains=search_query)
            | Q(manual_source_name__icontains=search_query)
            | Q(source__name__icontains=search_query)
        )

    if selected_source == "manual":
        qs = qs.filter(is_manual=True)
    elif selected_source:
        qs = qs.filter(source__slug=selected_source)

    if unread_only:
        qs = qs.exclude(
            user_states__user=request.user,
            user_states__is_read=True,
        )

    if bookmarked_only:
        qs = qs.filter(
            user_states__user=request.user,
            user_states__is_bookmarked=True,
        )

    articles = list(qs)
    if selected_tag:
        articles = _filter_by_gs_tag(articles, selected_tag)

    _attach_user_states(articles, request.user)

    # Recent 6-day quick-switch strip anchored near today or selected_date
    anchor_date = today_ist if (today_ist - timedelta(days=5)) <= selected_date <= today_ist else selected_date
    recent_dates = [anchor_date - timedelta(days=offset) for offset in range(6)]

    # GS breakdown for Summary modal & "By GS Paper" tab
    gs_buckets: list[dict] = []
    for tag in ALLOWED_GS_TAGS:
        matching = [a for a in articles if tag in (a.gs_tags or [])]
        if matching:
            unread_in_tag = sum(1 for a in matching if not a.user_is_read)
            gs_buckets.append(
                {
                    "tag": tag,
                    "count": len(matching),
                    "unread": unread_in_tag,
                    "articles": matching,
                }
            )
    untagged_articles = [a for a in articles if not (a.gs_tags or [])]
    if untagged_articles:
        gs_buckets.append(
            {
                "tag": "General",
                "count": len(untagged_articles),
                "unread": sum(1 for a in untagged_articles if not a.user_is_read),
                "articles": untagged_articles,
            }
        )

    sources = list(FeedSource.objects.filter(is_active=True).order_by("category", "name"))
    manual_form = ManualArticleForm(initial={"digest_date": selected_date})
    tag_base_url = f"{reverse('daily_digest')}?date={selected_date.isoformat()}"

    return render(
        request,
        "desk/digest.html",
        {
            "articles": articles,
            "selected_date": selected_date,
            "prev_date": prev_date,
            "next_date": next_date,
            "today_ist": today_ist,
            "recent_dates": recent_dates,
            "search_query": search_query,
            "selected_source": selected_source,
            "selected_tag": selected_tag,
            "status_filter": status_filter,
            "unread_only": unread_only,
            "bookmarked_only": bookmarked_only,
            "active_view": active_view,
            "gs_buckets": gs_buckets,
            "sources": sources,
            "total_today": total_today,
            "read_today": read_today,
            "unread_today": max(0, total_today - read_today),
            "notes_today": notes_today,
            "read_pct": read_pct,
            "manual_form": manual_form,
            "note_types": GroupNote.NoteType.choices,
            "tag_base_url": tag_base_url,
        },
    )


@login_required
def revision_vault(request: HttpRequest) -> HttpResponse:
    """Bookmarks and group-annotated articles across all dates."""
    active_tab = request.GET.get("tab", "bookmarks")
    if active_tab not in {"bookmarks", "notes"}:
        active_tab = "bookmarks"

    selected_tag = (request.GET.get("tag") or "").strip()
    search_query = (request.GET.get("q") or "").strip()
    from_date = _parse_date(request.GET.get("from_date"))
    to_date = _parse_date(request.GET.get("to_date"))

    qs = (
        Article.objects.select_related("source", "added_by")
        .prefetch_related("notes__author")
        .order_by("-digest_date", "-published_at", "-id")
    )

    if active_tab == "bookmarks":
        qs = qs.filter(
            user_states__user=request.user,
            user_states__is_bookmarked=True,
        )
    else:
        qs = qs.annotate(note_count=Count("notes")).filter(note_count__gt=0)

    if from_date:
        qs = qs.filter(digest_date__gte=from_date)
    if to_date:
        qs = qs.filter(digest_date__lte=to_date)
    if search_query:
        qs = qs.filter(
            Q(title__icontains=search_query)
            | Q(summary__icontains=search_query)
            | Q(notes__body__icontains=search_query)
        ).distinct()

    articles = list(qs)
    if selected_tag:
        articles = _filter_by_gs_tag(articles, selected_tag)

    _attach_user_states(articles, request.user)

    bookmark_count = UserArticleState.objects.filter(
        user=request.user, is_bookmarked=True
    ).count()
    noted_article_count = (
        Article.objects.annotate(note_count=Count("notes")).filter(note_count__gt=0).count()
    )
    tag_base_url = f"{reverse('revision_vault')}?tab={active_tab}"

    return render(
        request,
        "desk/bookmarks.html",
        {
            "active_tab": active_tab,
            "expand_notes": active_tab == "notes",
            "articles": articles,
            "selected_tag": selected_tag,
            "search_query": search_query,
            "from_date": from_date,
            "to_date": to_date,
            "bookmark_count": bookmark_count,
            "noted_article_count": noted_article_count,
            "note_types": GroupNote.NoteType.choices,
            "tag_base_url": tag_base_url,
        },
    )


@login_required
def add_manual_article(request: HttpRequest) -> HttpResponse:
    """Create a manual group link (or attach an initial note if URL already exists)."""
    if request.method == "POST":
        form = ManualArticleForm(request.POST)
        if form.is_valid():
            cleaned = form.cleaned_data
            canonical = canonicalize_url(cleaned["url"]) or cleaned["url"].strip()
            url_hash = compute_url_hash(canonical)
            digest_date = cleaned["digest_date"]
            note_body = (cleaned.get("note_body") or "").strip()
            note_type = cleaned.get("note_type") or GroupNote.NoteType.PRELIMS
            if note_type not in dict(GroupNote.NoteType.choices):
                note_type = GroupNote.NoteType.PRELIMS

            existing = Article.objects.filter(url_hash=url_hash).first()
            if existing:
                if note_body:
                    GroupNote.objects.create(
                        article=existing,
                        author=request.user,
                        note_type=note_type,
                        body=note_body,
                    )
                    messages.info(
                        request,
                        "This link was already in the desk — your group note has been added to it.",
                    )
                    return redirect(
                        f"{reverse('daily_digest')}?date={existing.digest_date.isoformat()}#article-{existing.id}"
                    )
                form.add_error(
                    "url",
                    f"This URL is already saved in the {existing.digest_date.isoformat()} digest.",
                )
            else:
                tags = normalize_gs_tags(cleaned.get("gs_tags"))
                if not tags:
                    tags = auto_tag_text(cleaned["title"], cleaned.get("summary") or "")
                summary = strip_html_and_truncate(cleaned.get("summary") or "", max_length=400)
                now_ist = timezone.now().astimezone(IST)
                if digest_date == now_ist.date():
                    published_at = timezone.now()
                else:
                    published_at = datetime.combine(digest_date, time(9, 0), tzinfo=IST)

                try:
                    article = Article.objects.create(
                        source=None,
                        manual_source_name=(cleaned.get("manual_source_name") or "").strip()
                        or "Group Link",
                        title=cleaned["title"].strip(),
                        url=canonical,
                        url_hash=url_hash,
                        summary=summary,
                        published_at=published_at,
                        digest_date=digest_date,
                        gs_tags=tags,
                        is_manual=True,
                        added_by=request.user,
                    )
                except IntegrityError:
                    form.add_error("url", "This URL already exists in the desk.")
                else:
                    if note_body:
                        GroupNote.objects.create(
                            article=article,
                            author=request.user,
                            note_type=note_type,
                            body=note_body,
                        )
                    messages.success(request, "Group link added to the Daily Digest.")
                    return redirect(
                        f"{reverse('daily_digest')}?date={article.digest_date.isoformat()}#article-{article.id}"
                    )
    else:
        initial_date = _parse_date(request.GET.get("date")) or timezone.localdate()
        form = ManualArticleForm(initial={"digest_date": initial_date})

    return render(request, "desk/add_article.html", {"form": form})


@login_required
@require_POST
def toggle_read_api(request: HttpRequest, article_id: int) -> JsonResponse:
    """Toggle read state for the logged-in user on an article."""
    article = get_object_or_404(Article, pk=article_id)
    state, _ = UserArticleState.objects.get_or_create(user=request.user, article=article)
    state.is_read = not state.is_read
    state.save(update_fields=["is_read", "updated_at"])
    return JsonResponse(
        {
            "ok": True,
            "article_id": article.id,
            "is_read": state.is_read,
            "is_bookmarked": state.is_bookmarked,
        }
    )


@login_required
@require_POST
def toggle_bookmark_api(request: HttpRequest, article_id: int) -> JsonResponse:
    """Toggle bookmark state for the logged-in user on an article."""
    article = get_object_or_404(Article, pk=article_id)
    state, _ = UserArticleState.objects.get_or_create(user=request.user, article=article)
    state.is_bookmarked = not state.is_bookmarked
    state.save(update_fields=["is_bookmarked", "updated_at"])
    return JsonResponse(
        {
            "ok": True,
            "article_id": article.id,
            "is_read": state.is_read,
            "is_bookmarked": state.is_bookmarked,
        }
    )


@login_required
@require_POST
def update_tags_api(request: HttpRequest, article_id: int) -> JsonResponse:
    """Update GS tags on an article from JSON payload."""
    article = get_object_or_404(Article, pk=article_id)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    raw_tags = payload.get("gs_tags", [])
    if not isinstance(raw_tags, list):
        return JsonResponse({"ok": False, "error": "gs_tags must be a list."}, status=400)

    article.gs_tags = normalize_gs_tags(raw_tags)
    article.save(update_fields=["gs_tags"])
    return JsonResponse({"ok": True, "article_id": article.id, "gs_tags": article.gs_tags})


@login_required
@require_POST
def add_note_api(request: HttpRequest, article_id: int) -> JsonResponse:
    """Add a collaborative GroupNote to an article."""
    article = get_object_or_404(Article, pk=article_id)
    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)
        note_type = (payload.get("note_type") or GroupNote.NoteType.PRELIMS).strip().upper()
        body = (payload.get("body") or "").strip()
    else:
        note_type = (request.POST.get("note_type") or GroupNote.NoteType.PRELIMS).strip().upper()
        body = (request.POST.get("body") or "").strip()

    if note_type not in dict(GroupNote.NoteType.choices):
        return JsonResponse({"ok": False, "error": "Invalid note type."}, status=400)
    if not body:
        return JsonResponse({"ok": False, "error": "Note body cannot be empty."}, status=400)

    note = GroupNote.objects.create(
        article=article,
        author=request.user,
        note_type=note_type,
        body=body,
    )
    created_ist = note.created_at.astimezone(IST)
    return JsonResponse(
        {
            "ok": True,
            "note": {
                "id": note.id,
                "article_id": article.id,
                "author": note.author.first_name or note.author.username,
                "note_type": note.note_type,
                "note_type_label": note.get_note_type_display(),
                "body": note.body,
                "created_at": created_ist.strftime("%d %b, %I:%M %p IST"),
                "can_delete": True,
            },
            "note_count": article.notes.count(),
        },
        status=201,
    )


@login_required
@require_POST
def delete_note_api(request: HttpRequest, note_id: int) -> JsonResponse:
    """Allow note author or staff to delete a GroupNote."""
    note = get_object_or_404(GroupNote, pk=note_id)
    if note.author_id != request.user.id and not request.user.is_staff:
        return JsonResponse({"ok": False, "error": "Permission denied."}, status=403)
    article_id = note.article_id
    note.delete()
    remaining = GroupNote.objects.filter(article_id=article_id).count()
    return JsonResponse(
        {"ok": True, "note_id": note_id, "article_id": article_id, "note_count": remaining}
    )


@csrf_exempt
@require_POST
def cron_fetch_feeds(request: HttpRequest) -> JsonResponse:
    """Token-protected cron endpoint to fetch active RSS feeds."""
    expected_secret = settings.CRON_SECRET
    if not expected_secret:
        return JsonResponse(
            {"ok": False, "error": "CRON_SECRET is not configured."},
            status=503,
        )

    auth_header = (request.headers.get("Authorization") or "").strip()
    if not auth_header.startswith("Bearer "):
        return JsonResponse({"ok": False, "error": "Unauthorized."}, status=401)

    token = auth_header[len("Bearer ") :].strip()
    if not token or not secrets.compare_digest(token, expected_secret):
        return JsonResponse({"ok": False, "error": "Unauthorized."}, status=401)

    stats = fetch_all_feeds()
    return JsonResponse({"ok": True, **stats.to_dict()})
