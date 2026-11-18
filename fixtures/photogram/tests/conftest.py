import pytest

from photogram.accounts import register
from photogram.models import Store


@pytest.fixture
def store():
    return Store()


@pytest.fixture
def people(store):
    """ana, ben, cai (public) and dee (private)."""
    return {n: register(store, n, private=(n == "dee")) for n in ("ana", "ben", "cai", "dee")}
