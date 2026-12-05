from datetime import date, datetime, timedelta
from pydantic import BaseModel, ConfigDict, Field, model_validator
from models.transaction import (
    Category,
    ClarificationField,
    ExtractionStatus,
    Source,
    Transaction,
    TransactionCandidate,
    TransactionStatus,
    TransactionType,
    AmountSource,
)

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
        raise TypeError("reference_date must be a date")
    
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
    
def _collect_offending_field(candidate: TransactionCandidate, *, reference_date: date, max_future_days: int) -> list[ClarificationField]:
    
    offending: list[ClarificationField] = []
    
    # - 1
    if(not isinstance(candidate.type, TransactionType)):
        offending.append(ClarificationField.TYPE)

    # - 2
    if(candidate.amount_source != AmountSource.EXPLICIT):
        offending.append(ClarificationField.AMOUNT)
        
    # - 3
    if(candidate.amount is None or 
       isinstance(candidate.amount, bool) or
       not isinstance(candidate.amount, int) or
       candidate.amount <= 0):
        offending.append(ClarificationField.AMOUNT)
    # - 4
    if(not isinstance(candidate.description, str) or
       candidate.description.strip() == ""):
        offending.append(ClarificationField.DESCRIPTION)
    
    # - 5    
    date_is_invalid = (not isinstance(candidate.transaction_date, date) or
       isinstance(candidate.transaction_date, datetime))
    if(date_is_invalid):
        offending.append(ClarificationField.TRANSACTION_DATE)
    # - 6
    if(not isinstance(candidate.status, TransactionStatus)):
        offending.append(ClarificationField.STATUS)
        
    # - 7
    if(candidate.type == TransactionType.EXPENSE and not 
       isinstance(candidate.category, Category)):
        offending.append(ClarificationField.CATEGORY)
    
    # - 8
    if(candidate.type == TransactionType.EXPENSE and
       isinstance(candidate.status, TransactionStatus) and
       candidate.status not in 
        {
        TransactionStatus.PAID, TransactionStatus.COMMITTED
        }):
        offending.append(ClarificationField.STATUS)
        
    # - 9
    if(candidate.type == TransactionType.INCOME and
       candidate.category is not None):
        offending.append(ClarificationField.CATEGORY)
        
    # - 10
    if(candidate.type == TransactionType.INCOME and
       isinstance(candidate.status, TransactionStatus) and
       candidate.status != TransactionStatus.RECEIVED):
        offending.append(ClarificationField.STATUS)
        
    # - 11
    if(not date_is_invalid and
       (candidate.type, candidate.status) in
       {
        (TransactionType.EXPENSE, TransactionStatus.PAID),
        (TransactionType.INCOME, TransactionStatus.RECEIVED)
       } and
       candidate.transaction_date > reference_date):
        offending.append(ClarificationField.TRANSACTION_DATE)
        
    # - 12
    if(not date_is_invalid and
       (candidate.type, candidate.status) == (TransactionType.EXPENSE, TransactionStatus.COMMITTED) and
       candidate.transaction_date > reference_date + timedelta(days=max_future_days)):
        offending.append(ClarificationField.TRANSACTION_DATE)
        
    return list(dict.fromkeys(offending))  # Remove duplicates while preserving order

def _merge_clarification_field(existing: list[ClarificationField], detected: list[ClarificationField]) -> list[ClarificationField]:
    return list(dict.fromkeys(existing + detected))

def _build_clarification_reason(existing_reason: str | None, *, existing_fields: list[ClarificationField], all_fields: list[ClarificationField]) -> str:
    
    cleaned = existing_reason.strip() if existing_reason else ""
    
    added = [f for f in all_fields if f not in existing_fields]
    
    # - 1
    if(cleaned and added):
        return f"{cleaned} (Additional missing or invalid fields: {', '.join(f.value for f in added)})"
    
    # - 2
    if(cleaned and not added):
        return cleaned
    
    # - 3
    if(not cleaned and all_fields):
        return f"Missing or invalid fields: {', '.join(f.value for f in all_fields)}"
    
    # - 4
    if(not cleaned and not all_fields):
        return "Transaction details are ambiguous or incomplete; please restate or clarify."