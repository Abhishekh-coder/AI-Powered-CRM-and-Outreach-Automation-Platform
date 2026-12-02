
"""
BE-40: Credit Tracking Service

Functions:
1. estimate_credits() - Calculates required credits.
2. check_budget() - Checks daily and monthly budgets.
3. record_usage() - Saves credit usage in PostgreSQL.

Includes custom error handling and database locking
to prevent concurrent requests from exceeding budgets.
"""

import psycopg

from backend.app.core.config import get_settings
from backend.app.core.db import get_conn


# Supported credit providers
ALLOWED_PROVIDERS = {"contactout", "snov", "manual"}

# Shared lock ID for all credit operations
CREDIT_LOCK_ID = 390040


# Custom exception when the credit budget is exceeded
class BudgetExceededError(Exception):
    """Raised when daily or monthly credit budget is exceeded."""
    pass


def validate_provider(provider):
    """Check whether the provider is supported."""

    if provider not in ALLOWED_PROVIDERS:
        raise ValueError("Unsupported provider")


def estimate_credits(provider, count):
    """
    Estimate the credits required for a provider.

    Existing mock providers charge one credit per lookup.
    Manual enrichment does not consume credits.
    """

    validate_provider(provider)

    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("Count must be a non-negative integer")

    if provider == "manual":
        return 0

    return count


def get_usage_totals(cur):
    """
    Get total credits used today and this month.

    Usage is calculated globally, matching the existing
    enrichment service's monthly budget approach.
    """

    cur.execute("""
        SELECT
            COALESCE(
                SUM(credits_used) FILTER (
                    WHERE created_at >= date_trunc('day', NOW())
                ), 0
            ),
            COALESCE(
                SUM(credits_used) FILTER (
                    WHERE created_at >= date_trunc('month', NOW())
                ), 0
            )
        FROM enrichment_requests
        WHERE status = 'completed'
    """)

    return cur.fetchone()


def check_budget(provider):
    """
    Check whether daily and monthly credit budgets are available.
    """

    validate_provider(provider)

    settings = get_settings()

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                daily_used, monthly_used = get_usage_totals(cur)

        # Check daily credit limit
        if daily_used >= settings.DAILY_CREDIT_BUDGET:
            raise BudgetExceededError(
                "Daily credit budget exceeded"
            )

        # Check monthly credit limit
        if monthly_used >= settings.MONTHLY_CREDIT_BUDGET:
            raise BudgetExceededError(
                "Monthly credit budget exceeded"
            )

        return {
            "daily_used": daily_used,
            "monthly_used": monthly_used,
            "daily_budget": settings.DAILY_CREDIT_BUDGET,
            "monthly_budget": settings.MONTHLY_CREDIT_BUDGET
        }

    except psycopg.Error as error:
        raise RuntimeError(
            "Database error while checking credit budget"
        ) from error


def record_usage(provider, credits, user_id):
    """
    Check budgets and record credit usage in PostgreSQL.

    A PostgreSQL advisory transaction lock ensures that
    concurrent requests check and update usage safely.
    """

    validate_provider(provider)

    # Validate credit amount
    if (
        isinstance(credits, bool)
        or not isinstance(credits, int)
        or credits < 0
    ):
        raise ValueError("Credits must be a non-negative integer")

    # Validate user ID
    if not user_id:
        raise ValueError("User ID is required")

    # No database entry is needed for zero credits
    if credits == 0:
        return {
            "provider": provider,
            "credits_used": 0,
            "recorded": False
        }

    settings = get_settings()

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:

                # Lock credit operations until transaction finishes
                cur.execute(
                    "SELECT pg_advisory_xact_lock(%s)",
                    (CREDIT_LOCK_ID,)
                )

                # Get the latest usage after acquiring the lock
                daily_used, monthly_used = get_usage_totals(cur)

                # Check daily budget before recording
                if daily_used + credits > settings.DAILY_CREDIT_BUDGET:
                    raise BudgetExceededError(
                        "Daily credit budget exceeded"
                    )

                # Check monthly budget before recording
                if monthly_used + credits > settings.MONTHLY_CREDIT_BUDGET:
                    raise BudgetExceededError(
                        "Monthly credit budget exceeded"
                    )

                # Insert usage into the existing database table
                cur.execute("""
                    INSERT INTO enrichment_requests (
                        provider,
                        requested_by,
                        credits_estimated,
                        credits_used,
                        status,
                        created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, NOW())
                    RETURNING id
                """, (
                    provider,
                    user_id,
                    credits,
                    credits,
                    "completed"
                ))

                usage_id = cur.fetchone()[0]

        # The database connection context commits successfully
        return {
            "id": str(usage_id),
            "provider": provider,
            "credits_used": credits,
            "daily_used": daily_used + credits,
            "monthly_used": monthly_used + credits,
            "recorded": True
        }

    except BudgetExceededError:
        # Preserve the original budget exception
        raise

    except psycopg.Error as error:
        # Handle database errors separately
        raise RuntimeError(
            "Database error while recording credit usage"
        ) from error
