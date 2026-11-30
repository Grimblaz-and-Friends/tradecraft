"""Use the shipped tests' isolation for every repository suite."""
from lib.tests.conftest import disabled_git_maintenance, isolated_machine_home


def pytest_configure(config):
    # lib/tests/conftest.py registers it too, so neither a whole run nor one shipped file run alone
    # warns of an unknown mark when the checker isn't loaded.
    config.addinivalue_line("markers", "starts(n): this test may start up to n programs")
