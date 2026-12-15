from datetime import date, datetime

import pytest
from core.validator import BatchValidationResult, ValidationResult, validate_candidate
from models.transaction import (
    AmountSource,
    Category,
    ExtractionStatus,
    Source,
    Transaction,
    TransactionCandidate,
    TransactionExtraction,
    TransactionStatus,
    TransactionType,
)
from pydantic import ValidationError


@pytest.fixture
def transaction() -> Transaction:
    extraction = TransactionExtraction(
        status=TransactionStatus.PAID,
        type=TransactionType.EXPENSE,
        amount=120_000,
        category=Category.CONNECTIVITY,
        description="Monthly internet bill",
        transaction_date=date(2027, 1, 7),
    )
    return Transaction.from_extraction(
        extraction,
        source=Source.CLI,
        reference_date=date(2027, 1, 7),
        max_future_days=30,
        source_message_id=None,
        source_position=None,
    )


@pytest.fixture
def candidate() -> TransactionCandidate:
    return TransactionCandidate(
        extraction_status=ExtractionStatus.NEEDS_CLARIFICATION,
        status=TransactionStatus.COMMITTED,
        type=TransactionType.EXPENSE,
        amount=None,
        category=Category.CONNECTIVITY,
        description="Monthly internet bill",
        transaction_date=date(2027, 1, 7),
        amount_source=None,
        clarification_fields=["amount"],
        clarification_reason="Amount is missing",
        source_position=None,
    )


@pytest.fixture
def valid_candidate() -> TransactionCandidate:
    return TransactionCandidate(
        extraction_status=ExtractionStatus.COMPLETE,
        status=TransactionStatus.PAID,
        type=TransactionType.EXPENSE,
        amount=120_000,
        category=Category.CONNECTIVITY,
        description="Monthly internet bill",
        transaction_date=date(2027, 1, 7),
        amount_source=AmountSource.EXPLICIT,
        clarification_fields=[],
        clarification_reason=None,
        source_position=0,
    )


# Suite 1: Return model contracts (Part A)
def test_validation_complete(transaction):
    valid_result = ValidationResult(
        status=ExtractionStatus.COMPLETE,
        transaction=transaction,
        candidate=None,
    )
    assert valid_result.is_complete is True


def test_validation_needs_clarification(candidate):
    needs_clarification_result = ValidationResult(
        status=ExtractionStatus.NEEDS_CLARIFICATION,
        transaction=None,
        candidate=candidate,
    )
    assert needs_clarification_result.is_complete is False


def test_validation_complete_no_transaction():
    with pytest.raises(ValidationError, match="transaction"):
        ValidationResult(
            status=ExtractionStatus.COMPLETE,
            transaction=None,
            candidate=None,
        )


def test_validation_complete_leftover_candidate(transaction, candidate):
    with pytest.raises(ValidationError, match="candidate"):
        ValidationResult(
            status=ExtractionStatus.COMPLETE,
            transaction=transaction,
            candidate=candidate,
        )


def test_validation_needs_clarification_no_candidate():
    with pytest.raises(ValidationError):
        ValidationResult(
            status=ExtractionStatus.NEEDS_CLARIFICATION,
            transaction=None,
            candidate=None,
        )


def test_validation_needs_clarification_has_transaction(transaction, candidate):
    with pytest.raises(ValidationError):
        ValidationResult(
            status=ExtractionStatus.NEEDS_CLARIFICATION,
            transaction=transaction,
            candidate=candidate,
        )


def test_validation_frozen(transaction, candidate):
    valid_result = ValidationResult(
        status=ExtractionStatus.COMPLETE, transaction=transaction, candidate=None
    )

    with pytest.raises(ValidationError, match="status"):
        valid_result.status = ExtractionStatus.NEEDS_CLARIFICATION  # type: ignore

    batch_result = BatchValidationResult(
        transactions=[transaction],
        clarifications=[candidate],
    )

    with pytest.raises(ValidationError, match="transactions"):
        batch_result.transactions = []


# Suite 2: Caller-context fail-fast guards (Part B)
def test_datetime_as_reference_date(valid_candidate):

    with pytest.raises(TypeError, match="reference_date"):
        validate_candidate(
            valid_candidate, reference_date=datetime(2027, 1, 7), source=Source.CLI
        )


def test_invalid_reference_date_format(valid_candidate):

    with pytest.raises(TypeError, match="reference_date"):
        validate_candidate(valid_candidate, reference_date=None, source=Source.CLI)


def test_bool_as_max_future_days(valid_candidate):

    with pytest.raises(TypeError, match="max_future_days"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=True,
            source=Source.CLI,
        )


def test_none_int_as_max_future_days(valid_candidate):

    with pytest.raises(TypeError, match="max_future_days"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days="30",
            source=Source.CLI,
        )


def test_negative_int_as_max_future_days(valid_candidate):

    with pytest.raises(ValueError, match="max_future_days"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=-1,
            source=Source.CLI,
        )


def test_zero_as_max_future_days(valid_candidate):

    validate_candidate(
        valid_candidate,
        reference_date=date(2027, 1, 7),
        max_future_days=0,
        source=Source.CLI,
    )


def test_invalid_source(valid_candidate):

    with pytest.raises(TypeError, match="source"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source="CLI",
        )


def test_Discord_blank_id(valid_candidate):

    with pytest.raises(ValueError, match="source_message_id"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.DISCORD,
            source_message_id="",
        )


def test_Discord_invalid_position(valid_candidate):

    with pytest.raises(TypeError, match="source_position"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.DISCORD,
            source_message_id="1234567890",
            source_position=None,
        )


def test_Discord_negative_position(valid_candidate):

    with pytest.raises(ValueError, match="source_position"):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.DISCORD,
            source_message_id="1234567890",
            position=-1,
        )
