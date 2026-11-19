"""Playlists."""
from .models import Playlist

MAX_TRACKS = 10_000


class Playlists:
    def __init__(self, library):
        self.library = library
        self.items = {}

    def create(self, owner, name, public=True):
        name = name.strip()
        if not name:
            raise ValueError("playlist needs a name")
        pl = Playlist(len(self.items) + 1, owner, name, [], public)
        self.items[pl.id] = pl
        return pl

    def _editable(self, user, playlist_id):
        pl = self.items.get(playlist_id)
        if pl is None:
            raise KeyError(f"no playlist {playlist_id}")
        if user != pl.owner and user not in pl.collaborators:
            raise PermissionError("not allowed to edit this playlist")
        return pl

    def add_collaborator(self, owner, playlist_id, user):
        pl = self.items[playlist_id]
        if owner != pl.owner:
            raise PermissionError("only the owner can add collaborators")
        pl.collaborators.add(user)

    def add(self, user, playlist_id, track_id, allow_duplicates=False):
        """Append a track. Duplicates are skipped (returns False) unless allowed."""
        pl = self._editable(user, playlist_id)
        self.library.get(track_id)
        if not allow_duplicates and track_id in pl.track_ids:
            return False
        if len(pl.track_ids) >= MAX_TRACKS:
            raise ValueError("playlist is full")
        pl.track_ids.append(track_id)
        return True

    def remove(self, user, playlist_id, track_id):
        """Remove the first occurrence of a track; KeyError if it is not in the playlist."""
        pl = self._editable(user, playlist_id)
        if track_id not in pl.track_ids:
            raise KeyError(f"track {track_id} not in playlist")
        pl.track_ids.remove(track_id)

    def move(self, user, playlist_id, src, dst):
        """Move the track at index src so that it ends up at index dst."""
        pl = self._editable(user, playlist_id)
        n = len(pl.track_ids)
        if not (0 <= src < n and 0 <= dst < n):
            raise IndexError("position out of range")
        track = pl.track_ids.pop(src)
        pl.track_ids.insert(dst, track)

    def total_ms(self, playlist_id):
        return sum(self.library.get(t).duration_ms for t in self.items[playlist_id].track_ids)

    def dedupe(self, user, playlist_id):
        """Remove repeated tracks, keeping the first occurrence; returns how many were removed."""
        pl = self._editable(user, playlist_id)
        seen, kept = set(), []
        for t in pl.track_ids:
            if t not in seen:
                seen.add(t)
                kept.append(t)
        removed = len(pl.track_ids) - len(kept)
        pl.track_ids = kept
        return removed

    def clean_version(self, user, playlist_id, name=None):
        """Copy of a playlist without explicit tracks, owned by user."""
        src = self.items[playlist_id]
        if not src.public and user != src.owner and user not in src.collaborators:
            raise PermissionError("private playlist")
        copy = self.create(user, name or f"{src.name} (clean)")
        copy.track_ids = [t for t in src.track_ids if not self.library.get(t).explicit]
        return copy

    def visible_to(self, user):
        """Playlists a user may see: public ones, their own, and ones they collaborate on; sorted by name."""
        items = [p for p in self.items.values() if p.public or p.owner == user or user in p.collaborators]
        return sorted(items, key=lambda p: (p.name.lower(), p.id))
