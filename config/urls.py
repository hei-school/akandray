from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Akandray — administration"
admin.site.site_title = "Akandray"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("tontines.urls")),
]
