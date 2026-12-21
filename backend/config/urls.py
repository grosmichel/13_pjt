from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("planner." + module))
    for module in ["accounts", "community", "datasets", "workspaces", "laws"]
]
urlpatterns += [
    path("api/v1/workplaces/<int:wid>/", include("planner." + module))
    for module in ["crud", "leaves", "solver"]
]
