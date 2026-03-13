"""
Excel parsing utilities for the Credilio data ingestion pipeline.

Each parser reads an ``.xlsx`` file with Pandas, validates the expected
columns, cleans the data, and returns a list of dictionaries ready for
bulk ORM insertion.

Design notes
------------
* Parsers are **pure functions** — they take a file path and return data.
  They do NOT touch the database so they can be tested in isolation.
* Column names are normalised (lowered + stripped) to handle minor
  formatting differences in the source Excel files.
* Rows with missing critical fields are logged and skipped rather than
  crashing the entire ingestion.
"""

import logging
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Expected column mappings  (Excel column → model field)
# ---------------------------------------------------------------------------

CUSTOMER_COLUMNS = {
    "customer_id": "customer_id",
    "first_name": "first_name",
    "last_name": "last_name",
    "age": "age",
    "phone_number": "phone_number",
    "monthly_salary": "monthly_salary",
    "approved_limit": "approved_limit",
    "current_debt": "current_debt",
}

LOAN_COLUMNS = {
    "loan_id": "loan_id",
    "customer_id": "customer_id",
    "loan_amount": "loan_amount",
    "tenure": "tenure",
    "interest_rate": "interest_rate",
    "monthly_payment": "monthly_installment",
    "emis_paid_on_time": "emis_paid_on_time",
    "date_of_approval": "start_date",  # Mapped from Excel 'Date of Approval'
    "end_date": "end_date",
}


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Lowercase, strip, and replace spaces/hyphens with underscores."""
    df.columns = (
        df.columns.str.strip()
        .str.lower()
        .str.replace(r"[\s\-]+", "_", regex=True)
    )
    return df


def _validate_columns(
    df: pd.DataFrame,
    required: dict[str, str],
    file_path: str,
) -> pd.DataFrame:
    """
    Ensure the DataFrame contains the expected columns.

    Raises ``ValueError`` if any required column is missing.
    Returns the DataFrame filtered to only the required columns.
    """
    missing = set(required.keys()) - set(df.columns)
    if missing:
        raise ValueError(
            f"Missing columns in {file_path}: {sorted(missing)}. "
            f"Found: {sorted(df.columns.tolist())}"
        )
    return df[list(required.keys())].rename(columns=required)


# ---------------------------------------------------------------------------
# Public parsers
# ---------------------------------------------------------------------------


def parse_customer_data(file_path: str | Path) -> list[dict[str, Any]]:
    """
    Parse ``customer_data.xlsx`` and return a list of customer dicts.

    Parameters
    ----------
    file_path : str | Path
        Absolute path to the Excel file.

    Returns
    -------
    list[dict]
        Each dict maps Customer model field names to their values.

    Raises
    ------
    FileNotFoundError
        If the file does not exist.
    ValueError
        If required columns are missing.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Customer data file not found: {file_path}")

    logger.info("Reading customer data from %s", file_path)
    df = pd.read_excel(file_path, engine="openpyxl")
    df = _normalise_columns(df)

    # Patch missing columns before strict validation
    if "current_debt" not in df.columns:
        logger.info("Column 'current_debt' missing from source; defaulting to 0.")
        df["current_debt"] = 0

    df = _validate_columns(df, CUSTOMER_COLUMNS, str(file_path))

    # --- Data cleaning ---
    df["phone_number"] = df["phone_number"].astype(str).str.strip()
    df["first_name"] = df["first_name"].astype(str).str.strip()
    df["last_name"] = df["last_name"].astype(str).str.strip()
    df["age"] = pd.to_numeric(df["age"], errors="coerce")
    df["monthly_salary"] = pd.to_numeric(df["monthly_salary"], errors="coerce")
    df["approved_limit"] = pd.to_numeric(df["approved_limit"], errors="coerce")
    df["current_debt"] = pd.to_numeric(df["current_debt"], errors="coerce").fillna(0)

    # Drop rows missing critical fields
    critical = ["customer_id", "first_name", "phone_number", "monthly_salary"]
    before = len(df)
    df = df.dropna(subset=critical)
    dropped = before - len(df)
    if dropped:
        logger.warning("Dropped %d customer rows with missing critical fields", dropped)

    records = df.to_dict(orient="records")
    logger.info("Parsed %d customer records from %s", len(records), file_path)
    return records


def parse_loan_data(file_path: str | Path) -> list[dict[str, Any]]:
    """
    Parse ``loan_data.xlsx`` and return a list of loan dicts.

    Parameters
    ----------
    file_path : str | Path
        Absolute path to the Excel file.

    Returns
    -------
    list[dict]
        Each dict maps Loan model field names to their values.

    Raises
    ------
    FileNotFoundError
        If the file does not exist.
    ValueError
        If required columns are missing.
    """
    file_path = Path(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"Loan data file not found: {file_path}")

    logger.info("Reading loan data from %s", file_path)
    df = pd.read_excel(file_path, engine="openpyxl")
    df = _normalise_columns(df)
    df = _validate_columns(df, LOAN_COLUMNS, str(file_path))

    # --- Data cleaning ---
    df["loan_amount"] = pd.to_numeric(df["loan_amount"], errors="coerce")
    df["tenure"] = pd.to_numeric(df["tenure"], errors="coerce")
    df["interest_rate"] = pd.to_numeric(df["interest_rate"], errors="coerce")
    df["monthly_installment"] = pd.to_numeric(df["monthly_installment"], errors="coerce")
    df["emis_paid_on_time"] = pd.to_numeric(df["emis_paid_on_time"], errors="coerce").fillna(0)
    df["start_date"] = pd.to_datetime(df["start_date"], errors="coerce").dt.date
    df["end_date"] = pd.to_datetime(df["end_date"], errors="coerce").dt.date

    # Drop rows missing critical fields
    critical = ["loan_id", "customer_id", "loan_amount", "tenure", "interest_rate"]
    before = len(df)
    df = df.dropna(subset=critical)
    dropped = before - len(df)
    if dropped:
        logger.warning("Dropped %d loan rows with missing critical fields", dropped)

    records = df.to_dict(orient="records")
    logger.info("Parsed %d loan records from %s", len(records), file_path)
    return records
