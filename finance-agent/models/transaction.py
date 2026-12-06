import time
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
    model_validator,
)


class TransactionType(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"


class TransactionStatus(StrEnum):
    PAID = "paid"
    RECEIVED = "received"
    COMMITTED = "committed"


class Category(StrEnum):
    FOOD_DRINKS = "food_drinks"
    TRANSPORTATION = "transportation"
    PERSONAL_CARE = "personal_care"
    CONNECTIVITY = "connectivity"
    ACADEMIC = "academic"
    OTHER = "other"


class Source(StrEnum):
    DISCORD = "discord"
    CLI = "cli"


class ExtractionStatus(StrEnum):
    COMPLETE = "complete"
    NEEDS_CLARIFICATION = "needs_clarification"


class ClarificationField(StrEnum):
    TYPE = "type"
    AMOUNT = "amount"
    CATEGORY = "category"
    DESCRIPTION = "description"
    TRANSACTION_DATE = "transaction_date"
    STATUS = "status"


class AmountSource(StrEnum):
    EXPLICIT = "explicit"
    ESTIMATED = "estimated"
    MISSING = "missing"


class TransactionCandidate(BaseModel):
    # Automatically trims whitespace on all strings
    model_config = ConfigDict(str_strip_whitespace=True)

    extraction_status: ExtractionStatus
    type: TransactionType | None = None
    amount: int | None = Field(default=None)
    category: Category | None = None
    description: str | None = Field(default=None)
    transaction_date: date | None = None
    status: TransactionStatus | None = None
    amount_source: AmountSource | None = None
    clarification_fields: list[ClarificationField] = Field(default_factory=list)
    clarification_reason: str | None = None
    position: StrictInt | None = Field(default=None, ge=0)

    @field_validator("clarification_fields", mode="before")
    @classmethod
    def default_empty_list_if_none(cls, value: object) -> object:
        if value is None:
            return []
        return value


class ExtractionBatch(BaseModel):
    candidates: list[TransactionCandidate] = Field(default_factory=list)


class TransactionExtraction(BaseModel):
    # Automatically trims whitespace on all strings before min_length checks run
    model_config = ConfigDict(str_strip_whitespace=True)

    type: TransactionType
    amount: StrictInt = Field(gt=0)  # int rejects bool/float; gt=0 means > 0
    category: Category | None = None
    description: str = Field(min_length=1)
    transaction_date: date
    status: TransactionStatus

    @field_validator("transaction_date", mode="before")
    @classmethod
    def reject_datetime(cls, value: object) -> object:
        # Runs before Pydantic parses the input so timestamps aren't silently truncated
        if isinstance(value, datetime):
            raise TypeError("transaction_date must be a calendar date, not a datetime")
        return value

    @model_validator(mode="after")
    def validate_combinations(self) -> "TransactionExtraction":
        # Cross-field rule 1: expense needs a category; income must have None
        if self.type == TransactionType.EXPENSE and self.category is None:
            raise ValueError("expense transactions require a category")
        if self.type == TransactionType.INCOME and self.category is not None:
            raise ValueError("income transactions cannot have a category")

        # Cross-field rule 2: income must be RECEIVED; expense must be PAID or COMMITTED
        if self.type == TransactionType.INCOME and self.status not in {
            TransactionStatus.RECEIVED
        }:
            raise ValueError("income transactions must have status RECEIVED")
        if self.type == TransactionType.EXPENSE and self.status not in {
            TransactionStatus.PAID,
            TransactionStatus.COMMITTED,
        }:
            raise ValueError("expense transactions must have status PAID or COMMITTED")

        return self


class Transaction(TransactionExtraction):
    # frozen=True locks the object after creation so no code can mutate fields in place
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    id: UUID
    logged_at: StrictInt = Field(gt=0)
    source: Source
    source_message_id: str | None = Field(default=None, min_length=1)
    source_position: StrictInt | None = Field(default=None, ge=0)  # ge=0 means >= 0

    @model_validator(mode="after")
    def validate_source_metadata(self) -> "Transaction":
        # - If source is DISCORD: source_message_id and source_position cannot be None
        if self.source == Source.DISCORD and (
            self.source_message_id is None or self.source_position is None
        ):
            raise ValueError(
                "discord transactions require source_message_id and source_position"
            )
        # - If source is CLI: source_message_id and source_position must both be None
        if self.source == Source.CLI and (
            self.source_message_id is not None or self.source_position is not None
        ):
            raise ValueError(
                "cli transactions cannot have source_message_id or source_position"
            )
        return self

    @classmethod
    def from_extraction(
        cls,
        extraction: TransactionExtraction,
        *,
        source: Source,
        reference_date: date,
        max_future_days: int = 30,
        source_message_id: str | None = None,
        source_position: int | None = None,
    ) -> "Transaction":
        if not isinstance(reference_date, date) or isinstance(reference_date, datetime):
            raise TypeError("reference_date must be a date")
        # Checks that reference_date is a date object and not a datetime object
        if (
            not isinstance(max_future_days, int)
            or isinstance(max_future_days, bool)
            or max_future_days < 0
        ):
            raise ValueError("max_future_days must be a non-negative integer")
        # Checks that max_future_days is a non-negative integer and not a boolean

        # Cross-field validation rules:

        # 1 - If status is PAID or RECEIVED: transaction_date cannot be after reference_date
        if (
            extraction.status in {TransactionStatus.PAID, TransactionStatus.RECEIVED}
            and extraction.transaction_date > reference_date
        ):
            raise ValueError(
                "PAID or RECEIVED transactions cannot have a transaction_date after the reference_date"
            )
        # 2 - If status is COMMITTED: transaction_date cannot be after reference_date + timedelta(days=max_future_days)
        if (
            extraction.status == TransactionStatus.COMMITTED
            and extraction.transaction_date
            > reference_date + timedelta(days=max_future_days)
        ):
            raise ValueError(
                "COMMITTED transactions cannot have a transaction_date after the reference_date + max_future_days"
            )

        return cls(
            id=uuid4(),
            type=extraction.type,
            amount=extraction.amount,
            category=extraction.category,
            description=extraction.description,
            transaction_date=extraction.transaction_date,
            status=extraction.status,
            logged_at=int(time.time()),
            source=source,
            source_message_id=source_message_id,
            source_position=source_position,
        )
