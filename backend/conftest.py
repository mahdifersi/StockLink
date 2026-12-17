import pytest
from django.core import mail


@pytest.fixture(autouse=True)
def _locmem_email(settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mail.outbox = []
    yield


@pytest.fixture
def scenario(db):
    from tests.factories import reference_scenario

    return reference_scenario()


@pytest.fixture(autouse=True)
def _reference_data(request):
    if "django_db" in {m.name for m in request.node.iter_markers()} or "db" in request.fixturenames:
        request.getfixturevalue("db") if "transactional_db" not in request.fixturenames else None
        from tests.factories import ensure_reference

        ensure_reference()
    yield
