from django.urls import include, path
from django.contrib import admin

urlpatterns = [path("admin/", admin.site.urls)]
urlpatterns += [
    path("api/v1/", include("planner." + module))
    for module in ["accounts", "community", "datasets", "workspaces", "laws"]
]
urlpatterns += [
    path("api/v1/workplaces/<int:wid>/", include("planner." + module))
    for module in ["crud", "leaves", "solver"]
]
# 팀장 앱: /api/v1/laws/, /api/v1/schedules/
urlpatterns += [path("api/v1/", include(app + ".urls")) for app in ["laws", "schedules"]]
