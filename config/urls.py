"""Root URL configuration for UPSC Daily Desk."""
from django.contrib import admin
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic.base import RedirectView

admin.site.site_header = "UPSC Daily Desk Admin"
admin.site.site_title = "UPSC Daily Desk"
admin.site.index_title = "Study Group & Feed Management"

urlpatterns = [
    path(
        "favicon.ico",
        RedirectView.as_view(url=static("img/favicon.svg"), permanent=False),
        name="favicon",
    ),
    path("admin/", admin.site.urls),
    path("", include("desk.urls")),
]
