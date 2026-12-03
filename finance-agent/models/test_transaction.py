from datetime import date, datetime
from transaction import Category, Source, Transaction, TransactionExtraction, TransactionStatus, TransactionType

try:
    bad_draft = TransactionExtraction(
        type=TransactionType.INCOME,
        amount=50000,
        category=Category.FOOD_DRINKS,  # Should fail: income must have category=None
        description="Freelance payout",
        transaction_date=date(2026, 12, 3),
        status=TransactionStatus.RECEIVED,
    )
    raise AssertionError("Validation should have failed for income with category")
except ValueError as e: 
    print(f"Validation correctly failed for income with category: {e}")