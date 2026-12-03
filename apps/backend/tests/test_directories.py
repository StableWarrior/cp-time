from unittest.mock import patch

import pytest

from apps.accounts.roles import Role
from apps.audit.models import AuditLog
from apps.directories.models import Position, Service

pytestmark = pytest.mark.django_db

CATALOGS = [
    ("positions", {"code": "p", "name": "Инженер"}, "directories.Position"),
    (
        "directories/services",
        {"code": "s", "name": "Сервис", "external_id": "001"},
        "directories.Service",
    ),
    (
        "directories/concessionaires",
        {"code": "c", "name": "Концедент"},
        "directories.Concessionaire",
    ),
    ("directories/work-types", {"code": "w", "name": "Разработка"}, "directories.WorkType"),
    (
        "work-schedules",
        {"code": "five", "name": "Пятидневка", "daily_norm_minutes": 480},
        "employees.WorkSchedule",
    ),
    ("departments", {"code": "d", "name": "Отдел"}, "departments.Department"),
    ("people", {"first_name": "Иван", "last_name": "Тестов"}, "employees.NaturalPerson"),
]


@pytest.mark.parametrize("route,payload,object_type", CATALOGS)
def test_catalog_lifecycle_is_revisioned_audited_and_never_deletes(
    api_client, admin_user, sign_in, route, payload, object_type
):
    sign_in(api_client, admin_user)
    created = api_client.post(f"/api/v1/{route}/", {**payload, "reason": "Создание"}, format="json")
    assert created.status_code == 201, created.content
    obj = created.json()
    path = f"/api/v1/{route}/{obj['id']}/"
    field = "last_name" if route == "people" else "name"
    data = {
        field: "Новое наименование",
        "expected_revision": obj["revision"],
        "reason": "Уточнение",
    }
    assert (
        api_client.patch(
            path, {field: "Без ревизии", "reason": "Проверка"}, format="json"
        ).status_code
        == 428
    )
    assert (
        api_client.patch(
            path, {field: "Без причины", "expected_revision": obj["revision"]}, format="json"
        ).status_code
        == 400
    )
    updated = api_client.patch(path, data, format="json")
    assert updated.status_code == 200, updated.content
    assert updated.json()["revision"] == obj["revision"] + 1
    assert api_client.patch(path, data, format="json").status_code == 409
    archived = api_client.post(
        path + "archive/",
        {"reason": "Архив", "expected_revision": updated.json()["revision"]},
        format="json",
    )
    assert archived.status_code == 200, archived.content
    assert not archived.json()["is_active"]
    assert api_client.get(path).status_code == 200
    assert api_client.delete(path).status_code == 405
    restored = api_client.post(
        path + "restore/",
        {"reason": "Возврат", "expected_revision": archived.json()["revision"]},
        format="json",
    )
    assert restored.status_code == 200 and restored.json()["is_active"]
    events = AuditLog.objects.filter(object_type=object_type, object_id=str(obj["id"])).order_by(
        "id"
    )
    assert events.count() == 4
    assert events.first().before == {}
    assert events.last().before["is_active"] is False
    assert all(event.actor_id == admin_user.pk for event in events)


@pytest.mark.parametrize("role", [Role.EMPLOYEE, Role.MANAGER, Role.ACCOUNTANT])
def test_non_admin_cannot_mutate_any_catalog(api_client, user_factory, sign_in, role):
    sign_in(api_client, user_factory("reader", role))
    for route, payload, _ in CATALOGS:
        assert (
            api_client.post(
                f"/api/v1/{route}/", {**payload, "reason": "Попытка"}, format="json"
            ).status_code
            == 403
        )
        assert (
            api_client.patch(
                f"/api/v1/{route}/1/",
                {"name": "Подмена", "expected_revision": 1, "reason": "Попытка"},
                format="json",
            ).status_code
            == 403
        )
        assert (
            api_client.post(
                f"/api/v1/{route}/1/archive/",
                {"expected_revision": 1, "reason": "Попытка"},
                format="json",
            ).status_code
            == 403
        )
    assert AuditLog.objects.count() == 0


def test_unique_external_ids_codes_and_read_filters(api_client, admin_user, sign_in):
    sign_in(api_client, admin_user)
    route = "/api/v1/directories/services/"
    for code in ["first", "second"]:
        assert (
            api_client.post(
                route, {"code": code, "name": code, "reason": "Создание"}, format="json"
            ).status_code
            == 201
        )
    first, second = Service.objects.order_by("id")
    assert (
        api_client.patch(
            f"{route}{first.pk}/",
            {"external_id": "0007", "reason": "Код 1С", "expected_revision": first.revision},
            format="json",
        ).status_code
        == 200
    )
    duplicate = api_client.patch(
        f"{route}{second.pk}/",
        {"external_id": "0007", "reason": "Код 1С", "expected_revision": second.revision},
        format="json",
    )
    assert duplicate.status_code == 400
    assert (
        api_client.patch(
            f"{route}{second.pk}/",
            {"code": "changed", "reason": "Подмена", "expected_revision": second.revision},
            format="json",
        ).status_code
        == 400
    )
    assert api_client.get(route, {"search": "second"}).json()["count"] == 1
    assert api_client.get(route, {"is_active": "false"}).json()["count"] == 0


def test_department_cycles_and_archive_dependencies(api_client, admin_user, departments, sign_in):
    a, b = departments
    b.parent = a
    b.save()
    sign_in(api_client, admin_user)
    path = f"/api/v1/departments/{a.pk}/"
    data = {"expected_revision": a.revision, "reason": "Изменение дерева"}
    assert api_client.patch(path, {**data, "parent_id": b.pk}, format="json").status_code == 400
    assert api_client.post(path + "archive/", data, format="json").status_code == 409
    a.refresh_from_db()
    assert a.parent_id is None and a.is_active and a.revision == 1
    assert AuditLog.objects.count() == 0


def test_person_and_department_reads_do_not_expand_employee_scope(
    api_client, user_factory, employee_factory, departments, sign_in
):
    a, b = departments
    worker = user_factory("own", Role.EMPLOYEE)
    own = employee_factory(worker, a)
    other = employee_factory(user_factory("other", Role.EMPLOYEE), b)
    sign_in(api_client, worker)
    people = api_client.get("/api/v1/people/", {"search": "other"})
    assert people.json()["count"] == 0
    assert api_client.get(f"/api/v1/people/{other.person_id}/").status_code == 404
    assert api_client.get(f"/api/v1/people/{own.person_id}/").status_code == 200
    assert api_client.get(f"/api/v1/departments/{b.pk}/").status_code == 404
    assert api_client.get("/api/v1/departments/").json()["count"] == 1


def test_schedule_validation_and_system_rate_codes(api_client, admin_user, sign_in):
    sign_in(api_client, admin_user)
    base = {"code": "bad", "name": "График", "reason": "Создание"}
    for invalid in [
        {"timezone": "Invalid/Zone"},
        {"daily_norm_minutes": 1441},
        {"daily_norm_minutes": 0},
    ]:
        assert (
            api_client.post(
                "/api/v1/work-schedules/", {**base, **invalid}, format="json"
            ).status_code
            == 400
        )
    rates = api_client.get("/api/v1/directories/rate-types/").json()["results"]
    assert {row["code"] for row in rates} == {"REGULAR", "OVERTIME", "WEEKEND_HOLIDAY"}
    assert (
        api_client.post(
            "/api/v1/directories/rate-types/", {**base, "code": "TRIPLE"}, format="json"
        ).status_code
        == 400
    )
    rate = rates[0]
    assert (
        api_client.patch(
            f"/api/v1/directories/rate-types/{rate['id']}/",
            {"coefficient": 3, "reason": "Подмена", "expected_revision": rate["revision"]},
            format="json",
        ).status_code
        == 400
    )


def test_catalog_audit_failure_rolls_back(admin_user):
    from apps.directories.services import change_catalog

    with patch("common.mutations.record", side_effect=RuntimeError("Audit failed")):
        with pytest.raises(RuntimeError):
            change_catalog(
                actor=admin_user,
                model=Position,
                values={"code": "p", "name": "Test"},
                reason="Создание",
            )
    assert not Position.objects.exists()


def test_openapi_preserves_patch_requirements_and_each_catalog_response():
    from drf_spectacular.generators import SchemaGenerator

    schema = SchemaGenerator().get_schema(request=None, public=True)
    checked = 0
    for path in schema["paths"].values():
        if "patch" not in path:
            continue
        reference = path["patch"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        component = schema["components"]["schemas"][reference.rsplit("/", 1)[1]]
        if "EntryUpdate" in reference:
            assert set(component["required"]) == {"expected_revision"}
        else:
            assert set(component["required"]) == {"expected_revision", "reason"}
        checked += 1
    assert checked == 11
    for route, _, object_type in CATALOGS:
        component_name = object_type.rsplit(".", 1)[1]
        for action in ["archive", "restore"]:
            endpoint = schema["paths"][f"/api/v1/{route}/{{id}}/{action}/"]["post"]
            response = endpoint["responses"]["200"]["content"]["application/json"]["schema"]
            assert response["$ref"] == f"#/components/schemas/{component_name}"
