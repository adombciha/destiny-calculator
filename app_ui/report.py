"""Session report model shared by the Streamlit page and its UI tabs."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from destiny_calculator import BirthData


# Lives in an imported module because Streamlit re-executes app.py on every run,
# which would otherwise create a distinct class object on each rerun.
@dataclass(frozen=True, slots=True)
class Report:
    """One calculation: who, for which moment, and each system's chart or error."""

    birth: BirthData
    query: datetime
    charts: Mapping[str, object]
    errors: Mapping[str, str]
