"""Tests for log_parser normalisation and aggregation."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from log_parser import parse_line, analyse_text, normalise_message as normalise

def test_normalise_masks_ids():
    assert normalise("Order sync failed for order 80697") == "Order sync failed for order #"
    assert normalise("Token expired for session 724834") == "Token expired for session #"

def test_parse_common_shape():
    e = parse_line("2026-12-08 09:41:31 ERROR [db] Deadlock detected txn 9830", 1)
    assert e["level"] == "ERROR" and e["service"] == "db" and e["bucket"] == "2026-12-08 09:00"

def test_analyse_counts():
    text = "\n".join([
        "2026-12-08 09:00:01 ERROR [db] DB connection timeout on shard 1",
        "2026-12-08 09:01:01 ERROR [db] DB connection timeout on shard 2",
        "2026-12-08 09:02:01 INFO [web] GET /health 200 OK",
    ])
    r = analyse_text(text)
    assert r["total_lines"] == 3 and r["parsed"] == 3
    assert r["level_counts"]["ERROR"] == 2 and r["level_counts"]["INFO"] == 1
    assert r["top_errors"][0]["count"] == 2

def test_unparsed_counted():
    r = analyse_text("not a log line\n2026-12-08 09:00:01 INFO [web] ok")
    assert r["unparsed"] == 1

if __name__ == "__main__":
    test_normalise_masks_ids(); test_parse_common_shape(); test_analyse_counts(); test_unparsed_counted()
    print("parser tests pass")

import unittest
class TestParser(unittest.TestCase):
    def test_a(self): test_normalise_masks_ids()
    def test_b(self): test_parse_common_shape()
    def test_c(self): test_analyse_counts()
    def test_d(self): test_unparsed_counted()
