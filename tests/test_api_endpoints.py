import os
import sys
import sqlite3
import unittest
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COLLECTOR_DIR = PROJECT_ROOT / "llama-monitor-src" / "collector"
sys.path.insert(0, str(COLLECTOR_DIR))

_test_password = tempfile.NamedTemporaryFile(
    mode="w", encoding="utf-8", delete=False
)
_test_password.write("temporary-test-password")
_test_password.close()

os.environ["DASHBOARD_USER"] = "unit-test"
os.environ["DASHBOARD_PASSWORD_FILE"] = _test_password.name
os.environ["LLAMA_INSTANCE_1_URL"] = "http://127.0.0.1:1"
os.environ["LLAMA_INSTANCE_1_KEY"] = "unit-test-key"

import collector


class ApiEndpointTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        collector.init_db(self.db)
        rows = [
            (10, "srv", "M", 100, 200, 10, 20, 5, 7, 11, 1, 0),
            (20, "srv", "M", 150, 260, 15, 28, 8, 8, 12, 2, 1),
            (30, "srv", "M", 10, 5, 2, 1, 1, 9, 13, 3, 0),
            (40, "srv", "M", 20, 15, 4, 3, 2, 10, 14, 0, 0),
        ]
        self.db.executemany("""
            INSERT INTO snapshots (
                ts, ts_epoch, instance, model, prompt_tokens_total,
                predicted_tokens_total, prompt_seconds_total,
                tokens_predicted_seconds_total, n_decode_total,
                prompt_tokens_seconds, predicted_tokens_seconds,
                requests_processing, requests_deferred
            ) VALUES ('test', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, rows)
        self.db.execute(
            "INSERT INTO current_models(instance, model, status, ts) VALUES (?, ?, ?, ?)",
            ("srv", "M", "loaded", "test")
        )
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            ("energy_rate", "0.2")
        )
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?)",
            ("energy_watts", '{"srv": 100}')
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_api_summary_all_and_filter(self):
        result = collector.api_summary(
            self.db, "/api/summary?range=all&instance=srv&model=M"
        )
        self.assertEqual(result["range"], "all")
        self.assertEqual(len(result["totals"]), 1)
        self.assertEqual(result["totals"][0]["prompt_tokens"], 170)
        self.assertEqual(result["totals"][0]["predicted_tokens"], 275)

    def test_api_series_preserves_dashboard_shape_and_totals(self):
        result = collector.api_series(self.db, "/api/series?range=all")
        self.assertEqual(
            set(result), {"start", "bucket_seconds", "buckets", "series"}
        )
        self.assertEqual(len(result["series"]), 1)
        self.assertEqual(sum(result["series"][0]["prompt_tokens"]), 170)
        self.assertEqual(sum(result["series"][0]["predicted_tokens"]), 275)

    def test_api_energy_uses_settings_and_shared_counter_deltas(self):
        result = collector.api_energy(self.db, "/api/energy?range=all")
        self.assertEqual(result["rate_per_kwh"], 0.2)
        self.assertEqual(result["watts"], {"srv": 100})
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["active_time_sec"], 50)
        self.assertEqual(result["totals"]["active_time_sec"], 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class ApiOverviewTests(unittest.TestCase):
    def test_overview_period_boundary_and_live_gauges(self):
        import tempfile
        from unittest.mock import patch

        fd, db_path = tempfile.mkstemp(prefix="overview-test-", suffix=".db")
        os.close(fd)
        try:
            db = sqlite3.connect(db_path)
            collector.init_db(db)
            samples = [
                ("t0", 92799, "srv", "M", 100, 200, 10, 20, 5, 7, 11, 1, 0),
                ("t1", 94600, "srv", "M", 150, 260, 15, 28, 8, 8, 12, 2, 1),
                ("t2", 96400, "srv", "M", 180, 300, 18, 32, 10, 9, 13, 3, 2),
                ("t3", 98200, "srv", "M", 200, 330, 20, 35, 12, 10, 14, 4, 3),
            ]
            db.executemany("""
                INSERT INTO snapshots (
                    ts, ts_epoch, instance, model, prompt_tokens_total,
                    predicted_tokens_total, prompt_seconds_total,
                    tokens_predicted_seconds_total, n_decode_total,
                    prompt_tokens_seconds, predicted_tokens_seconds,
                    requests_processing, requests_deferred
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, samples)
            db.execute(
                "INSERT INTO current_models(instance, model, status, ts) VALUES (?, ?, ?, ?)",
                ("srv", "M", "loaded", "t3")
            )
            db.commit()
            db.close()

            with patch.object(collector, "DB_PATH", db_path), \
                 patch.object(collector.time, "time", return_value=100000):
                result = collector.api_overview("/api/overview?range=1h")

            self.assertEqual(result["prev_totals"]["prompt_tokens"], 50)
            self.assertEqual(result["prev_totals"]["predicted_tokens"], 60)
            self.assertEqual(result["totals"]["prompt_tokens"], 50)
            self.assertEqual(result["totals"]["predicted_tokens"], 70)
            self.assertEqual(
                result["prev_totals"]["prompt_tokens"] +
                result["totals"]["prompt_tokens"], 100
            )
            self.assertEqual(
                result["prev_totals"]["predicted_tokens"] +
                result["totals"]["predicted_tokens"], 130
            )
            self.assertEqual(result["instance_live"]["srv"]["prompt_tps"], 10)
            self.assertEqual(result["instance_live"]["srv"]["predicted_tps"], 14)
            self.assertEqual(sum(result["series"]["series"][0]["prompt_tokens"]), 50)
            self.assertEqual(sum(result["series"]["series"][0]["predicted_tokens"]), 70)
            self.assertEqual(result["energy"]["totals"]["active_time_sec"], 12)
        finally:
            if os.path.exists(db_path):
                os.unlink(db_path)