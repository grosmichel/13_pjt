from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.db.models import Count
from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from .common import member, page
from .models import Post, Comment


class PostForm(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.username", read_only=True)
    comment_count = serializers.IntegerField(read_only=True)
    content = serializers.CharField(max_length=10000)

    class Meta:
        model = Post
        fields = (
            "id",
            "title",
            "content",
            "category",
            "author_id",
            "author_name",
            "created_at",
            "updated_at",
            "comment_count",
        )
        read_only_fields = ("author_id", "created_at", "updated_at")


class CommentForm(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.username", read_only=True)
    content = serializers.CharField(max_length=2000)

    class Meta:
        model = Comment
        fields = ("id", "content", "author_id", "author_name", "post_id", "created_at")
        read_only_fields = ("author_id", "post_id", "created_at")


def scoped_posts(request, wid):
    if wid is not None:
        member(request, wid)
    return Post.objects.filter(workplace_id=wid)


def check_category(request, wid, category):
    if category == "notice":
        if wid is None:
            raise PermissionDenied("공지는 사업장 게시판에서 작성할 수 있습니다.")
        member(request, wid, manager=True)


@never_cache
@api_view(["GET", "POST"])
def collection(request, post_id=None, wid=None):
    posts = scoped_posts(request, wid)
    if post_id is not None:
        parent = get_object_or_404(posts, pk=post_id)
        rows = Comment.objects.filter(post=parent).order_by("id")
        cls = CommentForm
    else:
        rows = posts.annotate(comment_count=Count("comment")).order_by("-id")
        cls = PostForm
    if request.method == "GET":
        if request.query_params.get("q"):
            rows = rows.filter(content__icontains=request.query_params["q"])
        return page(request, rows.select_related("author"), cls)
    form = cls(data=request.data)
    form.is_valid(raise_exception=True)
    if post_id is not None:
        form.save(author=request.user, post=parent)
    else:
        check_category(request, wid, form.validated_data.get("category"))
        form.save(author=request.user, workplace_id=wid)
    return Response(form.data, status=201)


@never_cache
@api_view(["GET", "PATCH", "DELETE"])
def detail(request, pk, post_id=None, wid=None):
    posts = scoped_posts(request, wid)
    parent = get_object_or_404(posts, pk=post_id) if post_id is not None else None
    obj = get_object_or_404(
        Comment.objects.filter(post=parent) if parent else posts, pk=pk
    )
    cls = CommentForm if parent else PostForm
    if request.method == "GET":
        return Response(cls(obj).data)
    if obj.author_id != request.user.pk:
        raise PermissionDenied("작성자만 변경할 수 있습니다.")
    if parent is None:
        check_category(request, wid, obj.category)
    if request.method == "DELETE":
        obj.delete()
        return Response(status=204)
    form = cls(obj, data=request.data, partial=True)
    form.is_valid(raise_exception=True)
    if parent is None:
        check_category(request, wid, form.validated_data.get("category"))
    form.save(**({} if parent else {"updated_at": timezone.now()}))
    return Response(form.data)


urlpatterns = [
    path("posts/", collection),
    path("posts/<int:pk>/", detail),
    path("posts/<int:post_id>/comments/", collection),
    path("posts/<int:post_id>/comments/<int:pk>/", detail),
    path("workplaces/<int:wid>/posts/", collection),
    path("workplaces/<int:wid>/posts/<int:pk>/", detail),
    path("workplaces/<int:wid>/posts/<int:post_id>/comments/", collection),
    path("workplaces/<int:wid>/posts/<int:post_id>/comments/<int:pk>/", detail),
]
