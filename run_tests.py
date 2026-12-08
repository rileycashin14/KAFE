#!/usr/bin/env python3
"""Run every test in tests/ (python3 run_tests.py), or some of them (python3 run_tests.py orders server).

Each test makes its own scratch database and never touches ~/KAFE-data. Exit status 0 only when everything passed.
"""
import os
import sys
import unittest
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "tests")

if __name__ == "__main__":
    warnings.simplefilter("ignore", ResourceWarning)
    sys.path.insert(0, TESTS)
    loader = unittest.TestLoader()
    names = sys.argv[1:]
    suite = unittest.TestSuite(loader.loadTestsFromName(f"test_{n}") for n in names) if names else loader.discover(TESTS)
    sys.exit(0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1)
