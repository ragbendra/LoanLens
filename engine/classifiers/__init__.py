"""Order matters: the first classifier that matches claims the difference (PRD 7.2)."""

from engine.classifiers.base import Classifier
from engine.classifiers.interest_mismatch import InterestMismatch
from engine.classifiers.missing_charge import MissingCharge
from engine.classifiers.penal_in_grace import PenalInGrace
from engine.classifiers.penal_mismatch import PenalMismatch

CLASSIFIERS: tuple[Classifier, ...] = (
    PenalInGrace(),
    MissingCharge(),
    InterestMismatch(),
    PenalMismatch(),
)
