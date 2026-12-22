from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("planner." + module))
    for module in ["accounts", "community", "datasets", "workspaces", "laws", "invitations"]
]
urlpatterns += [
    path("api/v1/workplaces/<int:wid>/", include("planner." + module))
    for module in ["crud", "leaves", "solver", "data_management"]
]

urlpatterns += [path("admin/", admin.site.urls)]
