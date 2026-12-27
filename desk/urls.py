"""URL routes for UPSC Daily Desk."""
from django.contrib.auth.views import LogoutView
from django.urls import path

from desk import views

urlpatterns = [
    path("login/", views.DeskLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("signup/", views.signup_view, name="signup"),
    path("", views.daily_digest, name="daily_digest"),
    path("bookmarks/", views.revision_vault, name="revision_vault"),
    path("add/", views.add_manual_article, name="add_manual_article"),
    path("api/articles/<int:article_id>/toggle-read/", views.toggle_read_api, name="toggle_read_api"),
    path(
        "api/articles/<int:article_id>/toggle-bookmark/",
        views.toggle_bookmark_api,
        name="toggle_bookmark_api",
    ),
    path("api/articles/<int:article_id>/tags/", views.update_tags_api, name="update_tags_api"),
    path("api/articles/<int:article_id>/notes/", views.add_note_api, name="add_note_api"),
    path("api/notes/<int:note_id>/delete/", views.delete_note_api, name="delete_note_api"),
    path("api/cron/fetch-feeds/", views.cron_fetch_feeds, name="cron_fetch_feeds"),
]
