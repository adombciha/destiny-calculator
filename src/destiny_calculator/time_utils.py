"""Limits for the flow-year ranges callers may request."""

DEFAULT_FLOW_YEARS = (0, 5)
MAX_FLOW_YEARS = 200


def validate_flow_years(years: object, message: str) -> tuple[int, int]:
    if (
        not isinstance(years, (tuple, list))
        or len(years) != 2
        or any(type(value) is not int or not 0 <= value <= MAX_FLOW_YEARS for value in years)
    ):
        raise ValueError(message)
    return years[0], years[1]
