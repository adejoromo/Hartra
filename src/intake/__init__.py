"""Hartra Step 3: bank adapter, normalizer, deduplicator, manual cash entry, intake tool."""
from src.intake.adapter import BankAdapter, MockBank  # noqa: F401
from src.intake.dedupe import split_new  # noqa: F401
from src.intake.evidence import (  # noqa: F401
    NO_THIRD_PARTY_RECORD,
    attach_note,
    attach_receipt,
    flags_for,
    has_third_party_record,
    lacks_receipt,
)
from src.intake.manual import add_cash_sale  # noqa: F401
from src.intake.normalizer import NormalizationError, normalize  # noqa: F401
from src.intake.tool import INTAKE_TOOL, intake  # noqa: F401
