import secrets
from datetime import date
from unittest.mock import Mock
import pytest
from rest_framework.test import APIClient
from .models import User, Dataset, SourceScenario, Comment, LawVersion, Membership, Workplace
from .laws import refresh
from .common import Conflict

pytestmark = pytest.mark.django_db
root = "/api/v1/"


def test_browser_auth():
    c = APIClient(enforce_csrf_checks=True)
    user = dict(
        username="tester", email="user@example.invalid", password=secrets.token_hex(12)
    )

    def send(path, body, expected, token=True):
        headers = {"HTTP_X_CSRFTOKEN": c.cookies["csrftoken"].value} if token else {}
        res = c.post(root + path + "/", body, format="json", **headers)
        assert res.status_code == expected, res.content
        return res

    send("auth/signup", user, 403, False)
    send("auth/login", user, 403, False)
    assert c.get(root + "auth/csrf/").status_code == 200
    send("auth/signup", dict(user, password_confirm="different"), 400)
    res = send(
        "auth/signup", dict(user, password_confirm=user["password"], is_staff=True), 201
    )
    assert "password" not in res.data and not User.objects.get().is_staff
    assert c.get(root + "auth/me/").data["username"] == "tester"
    send("workplaces", {}, 403, False)
    w = send(
        "workplaces",
        dict(name="사업장", industry="IT", work_system="교대", headcount=3, revision=5),
        201,
    ).data
    assert w["revision"] == 0 and w["role"] == "manager"
    send("auth/logout", {}, 204)
    assert c.get(root + "workplaces/").status_code == 403
    send("auth/login", dict(user, password="wrong"), 400)
    send("auth/login", user, 200)
    assert c.get(root + "workplaces/").data["count"] == 1


def test_account_settings_keep_membership_and_rotate_sessions():
    password = secrets.token_urlsafe(18)
    replacement = secrets.token_urlsafe(18)
    user = User.objects.create_user(username="profile", password=password)
    c, second = APIClient(), APIClient()
    for client in (c, second):
        assert client.login(username=user.username, password=password)
    site = c.post(root + "workplaces/", dict(
        name="사업장", industry="IT", work_system="교대", headcount=3
    ), format="json")
    assert site.status_code == 201
    updated = c.patch(root + "auth/me/", {
        "email": "new@example.invalid", "is_staff": True, "username": "other"
    }, format="json")
    assert updated.status_code == 200 and updated.data["username"] == "profile"
    user.refresh_from_db()
    assert user.email == "new@example.invalid" and not user.is_staff
    url = root + "auth/password/"
    assert c.post(url, {
        "current_password": password, "password": "12345678", "password_confirm": "12345678"
    }, format="json").status_code == 400
    assert c.post(url, {
        "current_password": password, "password": replacement, "password_confirm": replacement
    }, format="json").status_code == 204
    assert c.get(root + "auth/me/").status_code == 200
    assert second.get(root + "auth/me/").status_code == 403
    deactivate = root + "auth/deactivate/"
    assert c.post(deactivate, {"current_password": replacement}, format="json").status_code == 409
    Membership.objects.filter(user=user).update(role="employee")
    assert c.post(deactivate, {"current_password": password}, format="json").status_code == 400
    assert c.post(deactivate, {"current_password": replacement}, format="json").status_code == 204
    assert c.get(root + "auth/me/").status_code == 403
    assert not c.login(username=user.username, password=replacement)
    assert Membership.objects.filter(user=user).count() == 1


def test_community():
    c = APIClient()
    owner, other = [User.objects.create_user(username=k) for k in ("writer", "reader")]
    c.force_authenticate(owner)
    posts = root + "posts/"
    post = c.post(
        posts, dict(title="A", content="B", author_id=other.id), format="json"
    )
    assert post.status_code == 201 and post.data["author_id"] == owner.id
    url = posts + str(post.data["id"]) + "/"
    comment = c.post(url + "comments/", {"content": "C"}, format="json")
    assert c.get(posts).data["results"][0]["comment_count"] == 1
    child = url + "comments/" + str(comment.data["id"]) + "/"
    for path in (url, child):
        assert c.patch(path, dict(content="수정"), format="json").status_code == 200
        c.force_authenticate(other)
        assert c.patch(path, dict(content="무단"), format="json").status_code == 403
        assert c.delete(path).status_code == 403
        c.force_authenticate(owner)
    assert c.delete(url).status_code == 204
    assert not Comment.objects.exists()


def test_workplace_board_checks_scope_and_notice_role():
    c = APIClient()
    writer = User.objects.create_user(username="board-writer")
    reader = User.objects.create_user(username="board-staff")
    sites = [
        Workplace.objects.create(name=name, industry="서비스", headcount=1, work_system="교대", revision=0)
        for name in ("A", "B")
    ]
    a, b = sites
    Membership.objects.bulk_create([
        Membership(user=writer, workplace=a, role="manager", is_active=True),
        Membership(user=reader, workplace=a, role="employee", is_active=True),
        Membership(user=reader, workplace=b, role="manager", is_active=True),
    ])
    first = root + f"workplaces/{a.id}/posts/"
    second = root + f"workplaces/{b.id}/posts/"
    fields = {"title": "근무 일정", "content": "업무 공지", "category": "notice"}
    c.force_authenticate(writer)
    response = c.post(first, {**fields, "workplace_id": b.id}, format="json")
    assert response.status_code == 201
    suffix = f"{response.data['id']}/"
    assert c.get(second).status_code == 404
    c.force_authenticate(reader)
    assert len(c.get(first).data["results"]) == 1
    assert c.post(first, fields, format="json").status_code == 403
    assert c.post(second, fields, format="json").status_code == 201
    assert c.get(second + suffix).status_code == 404
    assert c.get(second + suffix + "comments/").status_code == 404
    assert c.get(root + "posts/" + suffix).status_code == 404
    assert c.post(first + suffix + "comments/", {"content": "확인"}, format="json").status_code == 201
    assert c.patch(first + suffix, {"content": "변경"}, format="json").status_code == 403


def test_distance():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(username="reader"))
    ds = Dataset.objects.create(title="CMS PBJ test")
    for n, h in enumerate([8, 7, 7, 25, "bad", None]):
        SourceScenario.objects.create(
            dataset=ds,
            source_key=str(n),
            country="USA",
            original_data=dict(
                classification="actual_daily_work_hours",
                work_hours=h,
                employee_key="private",
                job_codes="6",
                over_24h_flag=h == 25,
            ),
            record_count=1,
        )
    path = root + "datasets/recommendations/"
    params = dict(dataset_id=ds.pk, working_minutes=420, job_code="6")
    res = c.get(path, params)
    assert [r["source_key"] for r in res.data["results"]] == ["1", "2", "0"]
    assert b"private" not in res.content
    assert c.get(path, dict(params, limit=21)).status_code == 400
    assert (
        c.get(root + f"datasets/{ds.pk}/scenarios/", dict(job_code="6")).data["count"]
        == 6
    )


def test_law_update(settings, monkeypatch):
    article = dict(
        external_law_id="001872",
        article_number="1",
        law_name="테스트",
        effective_date="2027-01-01",
        source_url="https://www.law.go.kr/example",
        content="검토 전",
    )
    decree = dict(article, external_law_id="003058")
    monkeypatch.setattr("lawreview.services.fetch_laws", lambda *_: {
        "articles": [article, decree], "editions": [],
    })
    day = date(2027, 1, 1)
    assert refresh(day, day) == 2 and refresh(day, day) == 0
    article["content"] = "다른 본문"
    with pytest.raises(Conflict):
        refresh(day, day)
    assert LawVersion.objects.get(external_law_id="001872").content == "검토 전"


def test_invalid_json_shape():
    c = APIClient()
    c.force_authenticate(User.objects.create_user(username="staff"))
    assert c.post(root + "workplaces/", [], format="json").status_code == 400


def test_community_demo_fixture():
    from django.core.management import call_command

    call_command("loaddata", "community_demo", verbosity=0)
    comment = Comment.objects.get()
    assert (
        comment.post.author == comment.author
        and not comment.author.has_usable_password()
    )


def test_reference_session_isolation():
    ds = Dataset.objects.create(title="CMS PBJ test")
    row = SourceScenario.objects.create(
        dataset=ds,
        source_key="test",
        country="USA",
        original_data={"work_hours": 7},
        record_count=1,
    )
    path = root + "datasets/references/"
    c = APIClient()
    c.force_authenticate(User.objects.create_user(username="viewer"))
    body = {"scenario_id": row.pk, "working_minutes": 420}
    assert c.post(path, body, format="json").data[0]["working_minutes"] == 420
    other = APIClient()
    other.force_authenticate(User.objects.create_user(username="guest"))
    assert other.get(path).data == []
    assert c.delete(path, body, format="json").data == []


def test_reference_same_session_account_isolation():
    ds = Dataset.objects.create(title="CMS PBJ test")
    row = SourceScenario.objects.create(
        dataset=ds,
        source_key="isolated",
        country="USA",
        original_data={},
        record_count=1,
    )
    c = APIClient()
    first = User.objects.create_user(username="first")
    second = User.objects.create_user(username="second")
    path = root + "datasets/references/"
    c.force_authenticate(first)
    assert (
        c.post(
            path, {"scenario_id": row.pk, "working_minutes": 420}, format="json"
        ).status_code
        == 200
    )
    c.force_authenticate(second)
    assert c.get(path).data == []
    c.force_authenticate(first)
    assert len(c.get(path).data) == 1


def test_restore_and_persistent_copy(tmp_path, settings, monkeypatch):
    settings.WORKSPACE_DIR = tmp_path
    ds = Dataset.objects.create(title="CMS PBJ demo")
    source = SourceScenario.objects.create(
        dataset=ds,
        source_key="public-key",
        country="USA",
        original_data={
            "classification": "actual_daily_work_hours",
            "work_hours": 7,
            "employee_key": "private_employee",
            "facility_key": "private_unit",
        },
        record_count=1,
    )
    user = User.objects.create_user(username="owner")
    one, two = APIClient(), APIClient()
    one.force_authenticate(user)
    two.force_authenticate(User.objects.create_user(username="different"))
    refs = root + "datasets/references/"
    workspace = root + "datasets/workspace/"
    body = {"scenario_id": source.pk, "working_minutes": 420}
    assert one.put(refs, {"items": [body]}, format="json").data[0]["id"] == source.pk
    for bad in (
        [body, body],
        [{**body, "scenario_id": 2**70}],
        [{**body, "scenario_id": source.pk + 1}],
        [{**body, "working_minutes": False}],
        ["x"],
        [body] * 21,
    ):
        assert one.put(refs, {"items": bad}, format="json").status_code == 400
    assert one.get(refs).data[0]["working_minutes"] == 420
    assert one.put(refs, {"items": []}, format="json").data == []
    assert APIClient().get(workspace).status_code == 403
    copied = one.post(workspace, body, format="json")
    assert copied.status_code == 201 and b"private_" not in copied.content
    assert one.post(workspace, body, format="json").status_code == 409
    copy = copied.data[0]
    assert two.get(workspace).data == []
    key = dict(id=copy["id"], version=1)
    assert two.delete(workspace, key, format="json").status_code == 404
    new_session = APIClient()
    new_session.force_authenticate(user)
    assert new_session.get(workspace).data == copied.data
    edited = dict(key, note="검토", working_minutes=360)
    assert new_session.patch(workspace, edited, format="json").data[0]["version"] == 2
    assert one.patch(workspace, edited, format="json").status_code == 409
    assert one.delete(workspace, key, format="json").status_code == 409
    assert SourceScenario.objects.get().original_data["work_hours"] == 7
    key["version"] = 2
    with monkeypatch.context() as patch:
        patch.setattr("planner.workspaces.os.replace", Mock(side_effect=OSError))
        assert one.delete(workspace, key, format="json").status_code == 503
    assert one.get(workspace).data[0]["note"] == "검토"
    assert one.delete(workspace, key, format="json").data == []


def test_site_page_employee_lookup(django_assert_num_queries):
    from .models import Workplace, Membership, Employee

    user = User.objects.create_user(username="member")
    for i in range(21):
        w = Workplace.objects.create(
            name=f"사업장 {i}",
            industry="제조",
            headcount=1,
            work_system="교대",
            revision=0,
        )
        m = Membership.objects.create(
            user=user, workplace=w, is_active=True, role="employee"
        )
        if i == 20:
            e = Employee.objects.create(
                membership=m,
                workplace=w,
                employee_code="E",
                name="사원",
                skill_codes=[],
                is_active=True,
            )
    c = APIClient()
    c.force_authenticate(user)
    with django_assert_num_queries(2):
        first = c.get(root + "workplaces/").data
    assert first["count"] == 21 and len(first["results"]) == 20
    assert all(site["employee_id"] is None for site in first["results"])
    assert c.get(root + "workplaces/?page=2").data["results"][0]["employee_id"] == e.pk
