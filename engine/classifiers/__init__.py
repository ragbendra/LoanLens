"""Order matters: the first classifier that matches claims the difference (PRD 7.2)."""

from engine.classifiers.base import Classifier
from engine.classifiers.day_count_mismatch import DayCountMismatch
from engine.classifiers.duplicate_charge import DuplicateCharge
from engine.classifiers.interest_mismatch import InterestMismatch
from engine.classifiers.misallocation import Misallocation
from engine.classifiers.missing_charge import MissingCharge
from engine.classifiers.penal_in_grace import PenalInGrace
from engine.classifiers.penal_mismatch import PenalMismatch
from engine.classifiers.penal_on_penal import PenalOnPenal
from engine.classifiers.rate_mismatch import RateMismatch
from engine.classifiers.unexplained import Unexplained

CLASSIFIERS: tuple[Classifier, ...] = (
    DuplicateCharge(),
    RateMismatch(),
    InterestMismatch(),
    PenalInGrace(),
    PenalOnPenal(),
    DayCountMismatch(),
    PenalMismatch(),
    Misallocation(),
    MissingCharge(),
    Unexplained(),
)
