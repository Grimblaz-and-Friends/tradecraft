"""Use the shipped tests' isolation for every repository suite."""
from lib.tests.conftest import disabled_git_maintenance, isolated_machine_home


def pytest_configure(config):
    config.addinivalue_line("markers", "starts(n): this test may start up to n programs")
