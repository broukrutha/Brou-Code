"""Local service smoke tests. Configuration and records are disposable."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from voice_agent import config
from voice_agent.booking import store


class BookingFixture(unittest.TestCase):
    def setUp(self):
        store.close()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(store.close)
        config.BOOKINGS_DB_PATH = str(Path(directory.name) / "bookings.db")

    def book(self, uid, **overrides):
        payload = dict(cal_booking_uid=uid, cal_booking_id=100, event_type_id=2,
                       booking_date="2027-01-12", time_ist="10:00", start_utc="2027-01-12T04:30Z",
                       attendee_name="Test User", attendee_email="demo@example.invalid")
        return store.save_booking(**{**payload, **overrides})

    def rows(self):
        with sqlite3.connect(config.BOOKINGS_DB_PATH) as db:
            db.row_factory = sqlite3.Row
            return db.execute("select * from bookings order by id").fetchall()


class Smoke(BookingFixture):
    def test_first_booking_is_persisted(self):
        self.assertEqual(self.book("first")["id"], self.rows()[0]["id"])
