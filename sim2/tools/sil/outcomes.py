"""Explicit SIL outcomes for narrowly identified, known scenario failures."""


class ExpectedScenarioFailure(AssertionError):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


class UnexpectedPass(AssertionError):
    pass


def classify_scenario(expected_kind, failure, comparison_error=None):
    """Return the outcome, or raise for every unrelated failure.

    A comparison error always wins over an expected scenario failure.
    """
    if comparison_error:
        raise ValueError(comparison_error)
    if failure is not None:
        if isinstance(failure, ExpectedScenarioFailure) and failure.kind == expected_kind:
            return "expected_failed"
        raise failure
    if expected_kind:
        raise UnexpectedPass(f"Expected failure {expected_kind} did not occur; review the test and hardware evidence")
    return "complete"
