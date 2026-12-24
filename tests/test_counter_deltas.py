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


class CounterDeltaTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("""
            CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_epoch REAL NOT NULL,
                instance TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens_total INTEGER DEFAULT 0,
                predicted_tokens_total INTEGER DEFAULT 0,
                prompt_tokens_seconds REAL DEFAULT 0,
                predicted_tokens_seconds REAL DEFAULT 0,
                prompt_seconds_total REAL DEFAULT 0,
                tokens_predicted_seconds_total REAL DEFAULT 0,
                requests_processing INTEGER DEFAULT 0,
                requests_deferred INTEGER DEFAULT 0,
                n_decode_total INTEGER DEFAULT 0
            )
        """)
        self.add_sample(10, 100, 200, 10, 20, 5)
        self.add_sample(20, 150, 260, 15, 28, 8)
        self.add_sample(30, 10, 5, 2, 1, 1)
        self.add_sample(40, 20, 15, 4, 3, 2)

    def tearDown(self):
        self.db.close()

    def add_sample(self, ts, pt, ct, ps, cs, dec, model="M",
                   prompt_tps=7, predicted_tps=11, processing=1, deferred=0):
        self.db.execute("""
            INSERT INTO snapshots (
                ts_epoch, instance, model, prompt_tokens_total,
                predicted_tokens_total, prompt_seconds_total,
                tokens_predicted_seconds_total, n_decode_total,
                prompt_tokens_seconds, predicted_tokens_seconds,
                requests_processing, requests_deferred
            ) VALUES (?, 'srv', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (ts, model, pt, ct, ps, cs, dec,
              prompt_tps, predicted_tps, processing, deferred))
        self.db.commit()

    def test_all_time_counts_first_sample_and_resets(self):
        row = collector._summary_for_range(self.db, 0)[0]
        self.assertEqual(row["prompt_tokens"], 170)
        self.assertEqual(row["predicted_tokens"], 275)
        self.assertEqual(row["prompt_time_sec"], 19)
        self.assertEqual(row["predict_time_sec"], 31)
        self.assertEqual(row["decodes"], 10)

    def test_bounded_range_uses_pre_range_baseline(self):
        row = collector._summary_for_range(self.db, 20)[0]
        self.assertEqual(row["prompt_tokens"], 70)
        self.assertEqual(row["predicted_tokens"], 75)
        self.assertEqual(row["prompt_time_sec"], 9)
        self.assertEqual(row["predict_time_sec"], 11)
        self.assertEqual(row["decodes"], 5)

    def test_bounded_range_without_baseline_skips_first_sample(self):
        row = collector._summary_for_range(self.db, 5)[0]
        self.assertEqual(row["prompt_tokens"], 70)
        self.assertEqual(row["predicted_tokens"], 75)

    def test_until_limits_totals_and_latest_gauges(self):
        row = collector._summary_for_range(self.db, 20, until=30)[0]
        self.assertEqual(row["prompt_tokens"], 50)
        self.assertEqual(row["predicted_tokens"], 60)
        self.assertEqual(row["last_seen"], 20)
        self.assertEqual(row["prompt_tps"], 7)

    def test_series_totals_match_summary(self):
        summary = collector._summary_for_range(self.db, 0)[0]
        series = collector._series_for_range(
            self.db, 0, bucket_seconds=10
        )["series"][0]
        self.assertEqual(sum(series["prompt_tokens"]), summary["prompt_tokens"])
        self.assertEqual(sum(series["predicted_tokens"]), summary["predicted_tokens"])

    def test_energy_uses_same_timing_deltas(self):
        energy = collector._energy_payload(
            self.db, 0, "all", 0.2, {"srv": 100}
        )
        item = energy["items"][0]
        self.assertEqual(item["prompt_time_sec"], 19)
        self.assertEqual(item["predict_time_sec"], 31)
        self.assertEqual(item["active_time_sec"], 50)

    def test_idle_model_remains_visible_with_zero_period_deltas(self):
        self.add_sample(10, 500, 600, 50, 60, 10, model="Idle")
        self.add_sample(20, 500, 600, 50, 60, 10, model="Idle",
                        prompt_tps=0, predicted_tps=0, processing=0, deferred=0)

        rows = collector._summary_for_range(self.db, 20)
        idle = next(row for row in rows if row["model"] == "Idle")
        self.assertEqual(idle["prompt_tokens"], 0)
        self.assertEqual(idle["predicted_tokens"], 0)
        self.assertEqual(idle["last_seen"], 20)

        energy = collector._energy_payload(
            self.db, 20, "test", 0.2, {"srv": 100}
        )
        idle_energy = next(item for item in energy["items"] if item["model"] == "Idle")
        self.assertEqual(idle_energy["active_time_sec"], 0)

    def test_model_filter_with_pre_range_baseline(self):
        self.add_sample(10, 1000, 2000, 100, 200, 50, model="N")
        self.add_sample(20, 1015, 2025, 103, 205, 52, model="N")
        rows = collector._summary_for_range(self.db, 15, fm="N")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model"], "N")
        self.assertEqual(rows[0]["prompt_tokens"], 15)
        self.assertEqual(rows[0]["predicted_tokens"], 25)
        self.assertEqual(rows[0]["prompt_time_sec"], 3)
        self.assertEqual(rows[0]["predict_time_sec"], 5)
        self.assertEqual(rows[0]["decodes"], 2)

    def test_model_filter(self):
        self.add_sample(50, 7, 9, 3, 4, 2, model="N")
        rows = collector._summary_for_range(self.db, 0, fm="N")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["model"], "N")
        self.assertEqual(rows[0]["prompt_tokens"], 7)


    def test_adjacent_periods_do_not_double_count_boundary(self):
        previous = collector._summary_for_range(self.db, 20, until=30)[0]
        current = collector._summary_for_range(self.db, 30, until=41)[0]
        self.assertEqual((previous["prompt_tokens"], previous["predicted_tokens"]), (50, 60))
        self.assertEqual((current["prompt_tokens"], current["predicted_tokens"]), (20, 15))
        whole = collector._summary_for_range(self.db, 20)[0]
        self.assertEqual(previous["prompt_tokens"] + current["prompt_tokens"], whole["prompt_tokens"])
        self.assertEqual(previous["predicted_tokens"] + current["predicted_tokens"], whole["predicted_tokens"])

    def test_multiple_instances_have_independent_counters(self):
        self.db.execute("INSERT INTO snapshots (ts_epoch,instance,model,prompt_tokens_total,predicted_tokens_total,prompt_seconds_total,tokens_predicted_seconds_total,n_decode_total) VALUES (10,\"srv2\",\"M\",1000,2000,100,200,50),(20,\"srv2\",\"M\",1025,2040,104,207,53)")
        self.db.commit()
        rows = collector._summary_for_range(self.db, 0)
        by_instance = {row["instance"]: row for row in rows}
        self.assertEqual(by_instance["srv"]["prompt_tokens"], 170)
        self.assertEqual(by_instance["srv2"]["prompt_tokens"], 1025)
        self.assertEqual(by_instance["srv2"]["predicted_tokens"], 2040)

    def test_series_uses_global_timestamp_bounds_across_instances(self):
        self.db.execute("INSERT INTO snapshots (ts_epoch,instance,model,prompt_tokens_total,predicted_tokens_total,prompt_seconds_total,tokens_predicted_seconds_total,n_decode_total) VALUES (5,\"srv2\",\"M\",500,800,50,80,10),(15,\"srv2\",\"M\",510,820,52,83,12)")
        self.db.commit()
        series = collector._series_for_range(self.db, 0, bucket_seconds=10)
        self.assertEqual(series["start"], 5)
        self.assertEqual(series["buckets"], 4)
        for item in series["series"]:
            summary = next(row for row in collector._summary_for_range(self.db, 0) if row["instance"] == item["instance"] and row["model"] == item["model"])
            self.assertEqual(sum(item["prompt_tokens"]), summary["prompt_tokens"])
            self.assertEqual(sum(item["predicted_tokens"]), summary["predicted_tokens"])

    def test_series_uses_global_timestamp_bounds_across_models(self):
        self.add_sample(5, 500, 800, 50, 80, 10, model="N")
        self.add_sample(15, 510, 820, 52, 83, 12, model="N")
        series = collector._series_for_range(self.db, 0, bucket_seconds=10)
        self.assertEqual(series["start"], 5)
        self.assertEqual(series["buckets"], 4)
        summaries = {(r["instance"], r["model"]): r for r in collector._summary_for_range(self.db, 0)}
        for item in series["series"]:
            key = (item["instance"], item["model"])
            self.assertEqual(sum(item["prompt_tokens"]), summaries[key]["prompt_tokens"])
            self.assertEqual(sum(item["predicted_tokens"]), summaries[key]["predicted_tokens"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
