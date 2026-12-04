from datetime import date, datetime, timedelta
from pydantic import BaseModel, ConfigDict, Field, model_validator
from models.transaction import ClarificationField, ExtractionStatus, Source, Transaction, TransactionCandidate

class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)
    
    status: ExtractionStatus
    transaction: Transaction | None = None
    candidate: TransactionCandidate | None = None
    
    @model_validator(mode="after")
    def validate_candidate_and_transaction(self) -> "ValidationResult":
        # Cross-field validation rules:
        # 1 - COMPLETE: transaction must be provided, and candidate must be None
        if self.status == ExtractionStatus.COMPLETE and (self.transaction is None or self.candidate is not None):
            raise ValueError("COMPLETE status requires a transaction and no candidate")
            
        # 2 - NEEDS_CLARIFICATION: candidate must be provided, and transaction must be None
        if self.status == ExtractionStatus.NEEDS_CLARIFICATION and (self.transaction is not None or self.candidate is None):
            raise ValueError("NEEDS_CLARIFICATION status requires a candidate and no transaction")
            
        return self
    
    @property
    def is_complete(self) -> bool:
        return self.status == ExtractionStatus.COMPLETE

class BatchValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    transactions: list[Transaction] = Field(default_factory=list)
    clarifications: list[TransactionCandidate] = Field(default_factory=list)

def _validate_caller_context(candidate: TransactionCandidate, *, source: Source, reference_date: date, max_future_days: int, source_message_id: str | None)-> None:
    
    # 1 - If reference_date is not a date object or is a datetime object, raise ValueError
    if(isinstance(reference_date, datetime) or not isinstance(reference_date, date)):
        raise ValueError("reference_date must be a date")
    
    # 2 - If max_future_days is not an integer, raise TypeError, or is a negative integer, raise ValueError
    if(isinstance(max_future_days, bool) or not isinstance(max_future_days, int)):
        raise TypeError("max_future_days must be an integer")
    if max_future_days < 0:
        raise ValueError("max_future_days must be a non-negative integer")
    
    # 3 - If source is DISCORD
    if(source == Source.DISCORD):
        # 3a
        if(not isinstance(source_message_id, str) or source_message_id.strip() == ""):
            raise ValueError("discord transactions require source_message_id to be a non-empty string")
        # 3b
        if(candidate.source_position is None or isinstance(candidate.source_position, bool) or not isinstance(candidate.source_position, int) or candidate.source_position < 0):
            raise TypeError("discord transactions require source_position to be a non-negative integer")
        # 3c
        if(candidate.position < 0):
            raise ValueError("discord transactions require position to be a non-negative integer")
    
    # 4 - If source is CLI
    if(source == Source.CLI):
        if(source_message_id is not None):
            raise ValueError("cli transactions cannot have source_message_id")
    
#def _collect_offending_field(candidate: TransactionCandidate, *, reference_date: date, max_future_days: int) -> list[ClarificationField]:
    