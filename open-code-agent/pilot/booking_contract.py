"""Operator-owned acceptance suite. Only synthetic data and a temporary SQLite file."""
import concurrent.futures
import sqlite3
import threading
import unittest
from voice_agent.booking import store
import tempfile
from pathlib import Path
from voice_agent import config


class BookingContract(unittest.TestCase):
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

    def test_sequential_redelivery_returns_original_receipt(self):
        first = self.book("uid-1")
        self.assertEqual(self.book("uid-1"), first)
        self.assertRegex(first["ref_code"], r"^\d{6}$")
        self.assertEqual(len(self.rows()), 1)

    def test_changed_payload_preserves_first_write(self):
        first = self.book("uid-2", attendee_name="First")
        self.assertEqual(self.book("uid-2", attendee_name="Later"), first)
        self.assertEqual(self.rows()[0]["attendee_name"], "First")

    def test_cancelled_booking_stays_cancelled(self):
        first = self.book("uid-3")
        self.assertTrue(store.mark_cancelled("uid-3"))
        self.assertEqual(self.book("uid-3"), first)
        self.assertEqual(self.rows()[0]["status"], "cancelled")

    def test_distinct_uids_are_distinct(self):
        receipts = [self.book(uid) for uid in ("a", "b")]
        self.assertNotEqual(receipts[0]["id"], receipts[1]["id"])
        self.assertNotEqual(receipts[0]["ref_code"], receipts[1]["ref_code"])

    def test_retry_after_reopening_database(self):
        first = self.book("persistent")
        store.close()
        self.assertEqual(self.book("persistent"), first)

    def test_concurrent_delivery(self):
        self.book("warm-up")
        barrier = threading.Barrier(6)
        def deliver(i):
            try:
                barrier.wait(timeout=5)
                return self.book("same-delivery")
            finally:
                store.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            receipts = list(pool.map(deliver, range(6)))
        self.assertEqual(len({(r["id"], r["ref_code"]) for r in receipts}), 1)
        self.assertEqual(len(self.rows()), 2)

    def test_invalid_insert_does_not_poison_next_transaction(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.book("invalid", attendee_name=None)
        first = self.book("invalid")
        self.assertEqual(len(self.rows()), 1)
        self.assertIsInstance(first["id"], int)
