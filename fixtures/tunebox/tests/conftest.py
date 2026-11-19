import pytest

from tunebox.library import Library
from tunebox.playlists import Playlists


@pytest.fixture
def lib():
    lib = Library()
    lib.add("Blue Sky", "Nova", "Horizons", 200_000, genres=("pop", "synth"), year=2019)
    lib.add("Night Drive", "Nova", "Horizons", 245_000, genres=("synth", "electronic"), year=2019)
    lib.add("Skyline", "Atlas", "City Lights", 180_000, genres=("pop",), year=2021)
    lib.add("Thunder", "Atlas", "Storm", 210_000, explicit=True, genres=("rock",), year=2018)
    lib.add("Ocean Blue", "Mira", "Tides", 300_000, genres=("ambient", "electronic"), year=2020)
    lib.add("Lullaby", "Mira", "Tides", 150_000, genres=("ambient",), year=2020)
    return lib


@pytest.fixture
def pls(lib):
    return Playlists(lib)
