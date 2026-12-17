from datetime import date, datetime, timedelta

from models.transaction import (
    AmountSource,
    Category,
    ClarificationField,
    ExtractionStatus,
    Source,
    Transaction,
    TransactionCandidate,
    TransactionExtraction,
    TransactionStatus,
    TransactionType,
)
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ExtractionStatus
    transaction: Transaction | None = None
    candidate: TransactionCandidate | None = None

    @model_validator(mode="after")
    def validate_candidate_and_transaction(self) -> "ValidationResult":
        # Validation rules:
        # COMPLETE: transaction must be provided, and candidate must be None
        if self.status == ExtractionStatus.COMPLETE and (
            self.transaction is None or self.candidate is not None
        ):
            raise ValueError("COMPLETE status requires a transaction and no candidate")

        # NEEDS_CLARIFICATION: candidate must be provided, and transaction must be None
        if self.status == ExtractionStatus.NEEDS_CLARIFICATION and (
            self.transaction is not None or self.candidate is None
        ):
            raise ValueError(
                "NEEDS_CLARIFICATION status requires a candidate and no transaction"
            )

        return self

    @property
    def is_complete(self) -> bool:
        return self.status == ExtractionStatus.COMPLETE


class BatchValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    transactions: list[Transaction] = Field(default_factory=list)
    clarifications: list[TransactionCandidate] = Field(default_factory=list)


def _validate_caller_context(
    *,
    source: Source,
    reference_date: date,
    max_future_days: int,
    source_message_id: str | None,
) -> None:

    if isinstance(reference_date, datetime) or not isinstance(reference_date, date):
        raise TypeError("reference_date must be a date")

    if isinstance(max_future_days, bool) or not isinstance(max_future_days, int):
        raise TypeError("max_future_days must be an integer")
    if max_future_days < 0:
        raise ValueError("max_future_days must be a non-negative integer")

    if not isinstance(source, Source):
        raise TypeError("source must be a Source enum")
    if source == Source.DISCORD and (
        not isinstance(source_message_id, str) or source_message_id.strip() == ""
    ):
        raise ValueError(
            "discord transactions require source_message_id to be a non-empty string"
        )
    if source == Source.CLI and source_message_id is not None:
        raise ValueError("cli transactions cannot have source_message_id")


def _validate_caller_context_candidate_level_guard(
    candidate: TransactionCandidate,
    *,
    source: Source,
) -> None:
    if not isinstance(source, Source):
        raise TypeError("source must be a Source enum")
    if source == Source.DISCORD and candidate.source_position is None:
            raise TypeError(
                "discord transactions require source_position to be an integer"
            )


def _collect_offending_fields(
    candidate: TransactionCandidate, *, reference_date: date, max_future_days: int
) -> list[ClarificationField]:

    offending: list[ClarificationField] = []

    if not isinstance(candidate.type, TransactionType):
        offending.append(ClarificationField.TYPE)

    if candidate.amount_source != AmountSource.EXPLICIT:
        offending.append(ClarificationField.AMOUNT)

    if (
        candidate.amount is None
        or isinstance(candidate.amount, bool)
        or not isinstance(candidate.amount, int)
        or candidate.amount <= 0
    ):
        offending.append(ClarificationField.AMOUNT)
    if (
        not isinstance(candidate.description, str)
        or candidate.description.strip() == ""
    ):
        offending.append(ClarificationField.DESCRIPTION)

    date_is_invalid = not isinstance(candidate.transaction_date, date) or isinstance(
        candidate.transaction_date, datetime
    )
    if date_is_invalid:
        offending.append(ClarificationField.TRANSACTION_DATE)
    if not isinstance(candidate.status, TransactionStatus):
        offending.append(ClarificationField.STATUS)

    if candidate.type == TransactionType.EXPENSE and not isinstance(
        candidate.category, Category
    ):
        offending.append(ClarificationField.CATEGORY)

    if (
        candidate.type == TransactionType.EXPENSE
        and isinstance(candidate.status, TransactionStatus)
        and candidate.status
        not in {TransactionStatus.PAID, TransactionStatus.COMMITTED}
    ):
        offending.append(ClarificationField.STATUS)

    if candidate.type == TransactionType.INCOME and candidate.category is not None:
        offending.append(ClarificationField.CATEGORY)

    if (
        candidate.type == TransactionType.INCOME
        and isinstance(candidate.status, TransactionStatus)
        and candidate.status != TransactionStatus.RECEIVED
    ):
        offending.append(ClarificationField.STATUS)

    if (
        not date_is_invalid
        and (candidate.type, candidate.status)
        in {
            (TransactionType.EXPENSE, TransactionStatus.PAID),
            (TransactionType.INCOME, TransactionStatus.RECEIVED),
        }
        and candidate.transaction_date > reference_date
    ):
        offending.append(ClarificationField.TRANSACTION_DATE)

    if (
        not date_is_invalid
        and (candidate.type, candidate.status)
        == (TransactionType.EXPENSE, TransactionStatus.COMMITTED)
        and candidate.transaction_date
        > reference_date + timedelta(days=max_future_days)
    ):
        offending.append(ClarificationField.TRANSACTION_DATE)

    return list(dict.fromkeys(offending))


def _merge_clarification_fields(
    existing: list[ClarificationField], detected: list[ClarificationField]
) -> list[ClarificationField]:
    # Preserve existing field order and append newly detected fields without duplicates
    return list(dict.fromkeys(existing + detected))


def _build_clarification_reason(
    existing_reason: str | None,
    *,
    existing_fields: list[ClarificationField],
    all_fields: list[ClarificationField],
) -> str:

    cleaned = existing_reason.strip() if existing_reason else ""

    added = [f for f in all_fields if f not in existing_fields]

    # Existing reason plus newly detected fields: keep original reason and append only the new fields
    if cleaned and added:
        return f"{cleaned} (Additional missing or invalid fields: {', '.join(f.value for f in added)})"

    # Existing reason with no new fields: keep the cleaned existing reason
    if cleaned and not added:
        return cleaned

    # No existing reason, but offending fields exist: list all offending fields
    if not cleaned and all_fields:
        return f"Missing or invalid fields: {', '.join(f.value for f in all_fields)}"

    # No existing reason and no offending fields (e.g., upstream flagged NEEDS_CLARIFICATION): use generic fallback
    if not cleaned and not all_fields:
        return "Transaction details are ambiguous or incomplete; please restate or clarify."


def validate_candidate(
    candidate: TransactionCandidate,
    *,
    source: Source,
    reference_date: date,
    max_future_days: int = 30,
    source_message_id: str | None = None,
) -> ValidationResult:
    # Validate caller arguments and source metadata first; errors raise even if the candidate needs clarification
    _validate_caller_context(
        source=source,
        reference_date=reference_date,
        max_future_days=max_future_days,
        source_message_id=source_message_id,
    )

    _validate_caller_context_candidate_level_guard(
        candidate,
        source=source,
    )

    detected_offending_fields = _collect_offending_fields(
        candidate,
        reference_date=reference_date,
        max_future_days=max_future_days,
    )

    merged_offending_fields = _merge_clarification_fields(
        candidate.clarification_fields, detected_offending_fields
    )

    # Force clarification if upstream already flagged it or if any field rules failed
    if (
        candidate.extraction_status == ExtractionStatus.NEEDS_CLARIFICATION
        or len(merged_offending_fields) > 0
    ):
        reason = _build_clarification_reason(
            candidate.clarification_reason,
            existing_fields=candidate.clarification_fields,
            all_fields=merged_offending_fields,
        )
        # Return an updated copy so the caller's input candidate is not mutated
        updated_candidate = candidate.model_copy(
            update={
                "extraction_status": ExtractionStatus.NEEDS_CLARIFICATION,
                "clarification_fields": merged_offending_fields,
                "clarification_reason": reason,
            }
        )

        return ValidationResult(
            status=ExtractionStatus.NEEDS_CLARIFICATION, candidate=updated_candidate
        )

    source_position = candidate.source_position if source == Source.DISCORD else None

    extraction = TransactionExtraction(
        type=candidate.type,
        amount=candidate.amount,
        category=candidate.category,
        description=candidate.description,
        transaction_date=candidate.transaction_date,
        status=candidate.status,
    )

    tx = Transaction.from_extraction(
        extraction,
        source=source,
        reference_date=reference_date,
        max_future_days=max_future_days,
        source_message_id=source_message_id,
        source_position=source_position,
    )

    return ValidationResult(status=ExtractionStatus.COMPLETE, transaction=tx)


def validate_batch(
    candidates: list[TransactionCandidate],
    *,
    source: Source,
    reference_date: date,
    max_future_days: int = 30,
    source_message_id: str | None = None,
) -> BatchValidationResult:
    transactions: list[Transaction] = []
    clarifications: list[TransactionCandidate] = []

    # Calls _validate_caller_context_call_level_guard to validate the caller context for the entire batch

    _validate_caller_context(
        source=source,
        reference_date=reference_date,
        max_future_days=max_future_days,
        source_message_id=source_message_id,
    )
    # Validate each candidate with the same caller context; caller-context errors abort the entire batch
    for candidate in candidates:
        result = validate_candidate(
            candidate,
            source=source,
            reference_date=reference_date,
            max_future_days=max_future_days,
            source_message_id=source_message_id,
        )
        if result.is_complete:
            assert result.transaction is not None
            transactions.append(result.transaction)
        else:
            assert result.candidate is not None
            clarifications.append(result.candidate)

    return BatchValidationResult(
        transactions=transactions, clarifications=clarifications
    )
