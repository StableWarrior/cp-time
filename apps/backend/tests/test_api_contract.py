import pytest
from drf_spectacular.generators import SchemaGenerator


@pytest.mark.django_db
def test_delete_entry_contract_requires_revision_body():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    operation = schema["paths"]["/api/v1/time-entries/{id}/"]["delete"]
    body = operation["requestBody"]
    assert body["required"] is True
    reference = body["content"]["application/json"]["schema"]["$ref"].split("/")[-1]
    fields = schema["components"]["schemas"][reference]
    assert "expected_revision" in fields["required"]
    assert fields["properties"]["expected_revision"]["minimum"] == 1
    assert any(p["name"] == "Idempotency-Key" and p["required"] for p in operation["parameters"])
