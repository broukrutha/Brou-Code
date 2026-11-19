"""The track catalogue."""
from .models import Track


class Library:
    def __init__(self):
        self.tracks = {}
        self.play_counts = {}

    def add(self, title, artist, album, duration_ms, explicit=False, genres=(), year=2000):
        if duration_ms <= 0:
            raise ValueError("duration must be positive")
        track = Track(len(self.tracks) + 1, title, artist, album, duration_ms, explicit, tuple(g.lower() for g in genres), year)
        self.tracks[track.id] = track
        self.play_counts[track.id] = 0
        return track

    def get(self, track_id):
        if track_id not in self.tracks:
            raise KeyError(f"no track {track_id}")
        return self.tracks[track_id]

    def search(self, query, limit=20):
        """Case-insensitive search over title, artist and album.

        Title matches rank above artist matches, which rank above album matches; within a rank, more plays first,
        then title alphabetically.
        """
        q = query.strip().lower()
        if not q:
            return []
        scored = []
        for t in self.tracks.values():
            if q in t.title.lower():
                rank = 0
            elif q in t.artist.lower():
                rank = 1
            elif q in t.album.lower():
                rank = 2
            else:
                continue
            scored.append((rank, -self.play_counts[t.id], t.title.lower(), t.id))
        scored.sort()
        return [self.tracks[s[3]] for s in scored[:limit]]

    def by_artist(self, artist):
        """An artist's tracks (case-insensitive name), newest year first, then title."""
        name = artist.lower()
        items = [t for t in self.tracks.values() if t.artist.lower() == name]
        return sorted(items, key=lambda t: (-t.year, t.title))

    def albums(self, artist):
        """Distinct album names for an artist, oldest release first (an album's year = its earliest track)."""
        first = {}
        for t in self.by_artist(artist):
            first[t.album] = min(first.get(t.album, t.year), t.year)
        return sorted(first, key=lambda a: (first[a], a))

    def record_play(self, track_id):
        self.get(track_id)
        self.play_counts[track_id] += 1

    def top_tracks(self, n=10):
        """Most played first; ties by title. Tracks never played are not 'top'."""
        played = [t for t in self.tracks.values() if self.play_counts[t.id] > 0]
        played.sort(key=lambda t: (-self.play_counts[t.id], t.title))
        return played[:n]
