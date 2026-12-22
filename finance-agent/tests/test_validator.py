from datetime import date, datetime
from pprint import pprint
from uuid import UUID

import pytest
from core.validator import (
    BatchValidationResult,
    ValidationResult,
    validate_batch,
    validate_candidate,
)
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
        status=TransactionStatus.COMMITTED,
        type=TransactionType.EXPENSE,
        amount=120_000,
        category=Category.CONNECTIVITY,
        description="Monthly internet bill",
        transaction_date=date(2027, 1, 7),
        amount_source=AmountSource.EXPLICIT,
        clarification_fields=[],
        clarification_reason=None,
        source_position=None,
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

    with pytest.raises(TypeError, match="reference_date must be a date"):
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

    with pytest.raises(
        ValueError,
        match="discord transactions require source_message_id to be a non-empty string",
    ):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.DISCORD,
            source_message_id="",
        )


def test_Discord_invalid_position(valid_candidate):

    with pytest.raises(
        TypeError,
        match="discord transactions require source_position to be an integer",
    ):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.DISCORD,
            source_message_id="1234567890",
        )


def test_model_negative_position(valid_candidate):

    with pytest.raises(ValidationError) as exc_info:
        TransactionCandidate(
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
            source_position=-1,
        )
    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("source_position",)
    assert errors[0]["type"] == "greater_than_equal"


def test_CLI_non_null_source_message_id(valid_candidate):

    with pytest.raises(
        ValueError, match="cli transactions cannot have source_message_id"
    ):
        validate_candidate(
            valid_candidate,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source=Source.CLI,
            source_message_id="1234567890",
        )


def test_unknown_keyword_argument(valid_candidate):

    with pytest.raises(ValidationError) as exc_info:
        TransactionCandidate(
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
            unknown_field="unexpected",
        )

    errors = exc_info.value.errors()
    assert len(errors) == 1
    assert errors[0]["type"] == "extra_forbidden"
    assert errors[0]["loc"] == ("unknown_field",)


def test_empty_validate_batch_wrong_type_reference_date():

    with pytest.raises(TypeError, match="reference_date must be a date"):
        validate_batch(
            candidates=[],
            source=Source.CLI,
            reference_date=datetime(2027, 1, 7),
            max_future_days=30,
        )


def test_empty_validate_batch_wrong_type_max_future_days():

    with pytest.raises(TypeError, match="max_future_days"):
        validate_batch(
            candidates=[],
            source=Source.CLI,
            reference_date=date(2027, 1, 7),
            max_future_days=True,
        )


def test_empty_validate_negative_max_future_days():

    with pytest.raises(ValueError, match="max_future_days"):
        validate_batch(
            candidates=[],
            source=Source.CLI,
            reference_date=date(2027, 1, 7),
            max_future_days=-1,
        )


def test_empty_validate_batch_source_raw_string():

    with pytest.raises(TypeError, match="source"):
        validate_batch(
            candidates=[],
            source="CLI",
            reference_date=date(2027, 1, 7),
            max_future_days=30,
        )


def test_empty_validate_batch_Discord_blank_id():

    with pytest.raises(
        ValueError,
        match="discord transactions require source_message_id to be a non-empty string",
    ):
        validate_batch(
            candidates=[],
            source=Source.DISCORD,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source_message_id="",
        )


def test_empty_validate_batch_CLI_with_source_message_id():

    with pytest.raises(
        ValueError, match="cli transactions cannot have source_message_id"
    ):
        validate_batch(
            candidates=[],
            source=Source.CLI,
            reference_date=date(2027, 1, 7),
            max_future_days=30,
            source_message_id="1234567890",
        )


# Suite 3: Happy-path promotion (Part C)
def test_paid_expense_happy_path(valid_candidate):

    paid_expense_candidate = valid_candidate.model_copy(
        update={"status": TransactionStatus.PAID, "transaction_date": date.today()}
    )
    result = validate_candidate(
        paid_expense_candidate,
        reference_date=date.today(),
        max_future_days=30,
        source=Source.CLI,
    )

    wrong_date_result = validate_candidate(
        paid_expense_candidate,
        reference_date=date(2026, 1, 15),
        max_future_days=30,
        source=Source.CLI,
    )

    assert result.status == ExtractionStatus.COMPLETE
    assert result.candidate is None
    assert result.transaction is not None
    assert isinstance(result.transaction.id, UUID)
    assert isinstance(result.transaction.logged_at, int)
    assert result.transaction.logged_at > 0

    with pytest.raises(ValidationError, match="Instance is frozen"):
        result.transaction.amount = 999

    assert wrong_date_result.status == ExtractionStatus.NEEDS_CLARIFICATION
    assert wrong_date_result.candidate is not None
    assert wrong_date_result.transaction is None


def test_committed_expense_happy_path(valid_candidate):

    committed_expense_candidate = valid_candidate.model_copy(
        update={
            "status": TransactionStatus.COMMITTED,
            "transaction_date": date(2027, 1, 7),
        }
    )
    result = validate_candidate(
        committed_expense_candidate,
        reference_date=date(2026, 12, 8),
        max_future_days=30,
        source=Source.CLI,
    )

    assert result.status == ExtractionStatus.COMPLETE


def test_received_income_happy_path(valid_candidate):

    received_income_candidate = valid_candidate.model_copy(
        update={
            "status": TransactionStatus.RECEIVED,
            "type": TransactionType.INCOME,
            "transaction_date": date(2026, 12, 20),
            "category": None,
        }
    )
    result = validate_candidate(
        received_income_candidate,
        reference_date=date.today(),
        max_future_days=30,
        source=Source.CLI,
    )

    assert result.status == ExtractionStatus.COMPLETE, (
        f"Expected COMPLETE for valid RECEIVED income, got {result.status.value}. "
        f"Flagged: {result.candidate.clarification_fields} | Reason: {result.candidate.clarification_reason}"
    )


def test_Discord_metadata_happy_path(valid_candidate):

    discord_candidate = valid_candidate.model_copy(
        update={
            "status": TransactionStatus.COMMITTED,
            "transaction_date": date(2027, 1, 7),
            "source_position": 3,
        }
    )
    result = validate_candidate(
        discord_candidate,
        reference_date=date(2026, 12, 8),
        max_future_days=30,
        source=Source.DISCORD,
        source_message_id="msg_42",
    )

    assert result.status == ExtractionStatus.COMPLETE
    assert result.transaction.source_message_id == "msg_42"
    assert result.transaction.source_position == 3


def test_CLI_position_stripping_happy_path(valid_candidate):

    cli_candidate = valid_candidate.model_copy(
        update={
            "status": TransactionStatus.COMMITTED,
            "transaction_date": date(2027, 1, 7),
            "source_position": 5,
        }
    )
    result = validate_candidate(
        cli_candidate,
        reference_date=date(2026, 12, 8),
        max_future_days=30,
        source=Source.CLI,
    )

    assert result.status == ExtractionStatus.COMPLETE
    assert result.transaction.source_message_id is None
    assert result.transaction.source_position is None


# Suite 4: Soft triage and all 12 domain rules (Part C)
# def
