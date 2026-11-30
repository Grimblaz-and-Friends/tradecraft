"""Let a fixture wider than one test say how many programs it may start each time it is set up."""


def may_start(count):
    """Mark the fixture function beneath `@pytest.fixture` as starting up to `count` programs."""
    def declare(function):
        function.programs_it_may_start = count
        return function
    return declare
