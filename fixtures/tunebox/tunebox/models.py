"""Domain objects."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Track:
    id: int
    title: str
    artist: str
    album: str
    duration_ms: int
    explicit: bool = False
    genres: tuple = ()
    year: int = 2000


@dataclass
class Playlist:
    id: int
    owner: str
    name: str
    track_ids: list = field(default_factory=list)
    public: bool = True
    collaborators: set = field(default_factory=set)


@dataclass(frozen=True)
class Play:
    user: str
    track_id: int
    ms_played: int
    day: int          # days since epoch, for streaks
