"""Tests for SQLite store."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from store import connect, save_entries, count_by_level

def test_round_trip():
    fd, path = tempfile.mkstemp(suffix=".db"); os.close(fd)
    try:
        conn = connect(path)
        n = save_entries(conn, "t.log", [
            {"line_no":1,"timestamp":"2026-12-08 09:00:01","bucket":"2026-12-08 09:00","level":"ERROR","service":"db","message":"oops","raw":"x"}])
        assert n==1
        assert count_by_level(conn)=={"ERROR":1}
        print("store test pass")
    finally:
        os.unlink(path)
if __name__=="__main__":
    test_round_trip()

import unittest
class TestStore(unittest.TestCase):
    def test_a(self): test_round_trip()
