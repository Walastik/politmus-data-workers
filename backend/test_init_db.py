import os
import threading
import unittest
from unittest.mock import patch

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://postgres:postgres@localhost:5432/politmus_test",
)

from sqlalchemy import text

import init_db
from database import engine


def _test_database_available():
    if not os.environ.get("DATABASE_URL", "").endswith("_test"):
        return False
    try:
        with engine.connect():
            return True
    except Exception:
        return False


@unittest.skipUnless(_test_database_available(), "needs a reachable *_test Postgres database")
class EnsureSchemaTests(unittest.TestCase):
    def setUp(self):
        init_db.ensure_schema()

    def test_applied_schema_is_not_applied_again(self):
        with patch("init_db._apply_schema") as apply:
            self.assertFalse(init_db.ensure_schema())
            apply.assert_not_called()
            self.assertTrue(init_db.ensure_schema(force=True))
            apply.assert_called_once()

    def test_new_version_is_applied_once_and_old_one_stays_recorded(self):
        def forget():
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM schema_versions WHERE fingerprint = 'test-new'"))

        self.addCleanup(forget)
        with patch("init_db.schema_fingerprint", return_value="test-new"):
            self.assertTrue(init_db.ensure_schema())
            self.assertFalse(init_db.ensure_schema())
        self.assertFalse(init_db.ensure_schema())

    def test_current_schema_does_not_wait_for_another_jobs_transaction(self):
        with engine.connect() as other:
            other.execute(text("LOCK TABLE bills, officials IN ACCESS EXCLUSIVE MODE"))
            with patch("init_db.time.sleep") as sleep:
                self.assertFalse(init_db.ensure_schema())
            sleep.assert_not_called()
            other.rollback()

    def test_blocked_change_gives_up_its_locks_and_retries(self):
        other = engine.connect()
        self.addCleanup(other.close)
        other.execute(text("SELECT 1 FROM bills LIMIT 1"))  # open transaction, as enrich had

        def release(_seconds):
            other.rollback()

        with patch("init_db.LOCK_TIMEOUT", "200ms"), patch(
            "init_db.time.sleep", side_effect=release
        ) as sleep:
            self.assertTrue(init_db.ensure_schema(force=True))
        sleep.assert_called_once()

    def test_two_processes_can_start_together(self):
        errors = []

        def run():
            try:
                init_db.ensure_schema(force=True)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
