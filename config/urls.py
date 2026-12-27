"""Root URL configuration for UPSC Daily Desk."""
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "UPSC Daily Desk Admin"
admin.site.site_title = "UPSC Daily Desk"
admin.site.index_title = "Study Group & Feed Management"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("desk.urls")),
]
