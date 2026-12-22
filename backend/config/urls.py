from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.decorators.http import require_safe

urlpatterns = [
    path("api/v1/", include("planner." + module))
    for module in ["accounts", "community", "datasets", "workspaces", "laws", "invitations"]
]
urlpatterns += [
    path("api/v1/workplaces/<int:wid>/", include("planner." + module))
    for module in ["crud", "leaves", "solver", "data_management"]
]

urlpatterns += [path("admin/", admin.site.urls)]


@require_safe
def spa(request):
    """빌드된 Vue 화면(history 라우팅). API·관리자·정적 경로와 파일 주소(확장자)가 아니면 index.html 을 돌려준다."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise Http404()
    return FileResponse(index.open("rb"), content_type="text/html; charset=utf-8")


urlpatterns += [re_path(r"^(?!(?:api|admin|static)(?:/|$))(?!.*\.[A-Za-z0-9]+/?$).*$", spa)]
