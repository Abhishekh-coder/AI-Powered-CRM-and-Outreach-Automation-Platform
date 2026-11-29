
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from backend.app.services import credit_service as service


def setup_mock_db(fetch_values):
    cursor = MagicMock()
    cursor.fetchone.side_effect = fetch_values

    connection = MagicMock()

    @contextmanager
    def mock_cursor():
        yield cursor

    @contextmanager
    def mock_connection():
        yield connection

    connection.cursor = mock_cursor

    return cursor, mock_connection


def test_estimate_credits():
    assert service.estimate_credits("contactout", 5) == 5
    assert service.estimate_credits("snov", 3) == 3
    assert service.estimate_credits("manual", 5) == 0


def test_estimate_credits_rejects_invalid_count():
    with pytest.raises(ValueError):
        service.estimate_credits("contactout", -1)


def test_estimate_credits_rejects_invalid_provider():
    with pytest.raises(ValueError):
        service.estimate_credits("unknown", 2)


def test_check_budget_returns_usage():
    cursor, mock_db = setup_mock_db([(10, 100)])

    settings = SimpleNamespace(
        DAILY_CREDIT_BUDGET=50,
        MONTHLY_CREDIT_BUDGET=1000
    )

    with patch.object(service, "get_conn", return_value=mock_db()):
        with patch.object(service, "get_settings", return_value=settings):
            result = service.check_budget("contactout")

    assert result["daily_used"] == 10
    assert result["monthly_used"] == 100
    assert result["daily_budget"] == 50
    assert result["monthly_budget"] == 1000


def test_check_budget_raises_when_daily_limit_reached():
    _, mock_db = setup_mock_db([(50, 100)])

    settings = SimpleNamespace(
        DAILY_CREDIT_BUDGET=50,
        MONTHLY_CREDIT_BUDGET=1000
    )

    with patch.object(service, "get_conn", return_value=mock_db()):
        with patch.object(service, "get_settings", return_value=settings):
            with pytest.raises(service.BudgetExceededError):
                service.check_budget("contactout")


def test_record_usage_saves_credit_usage():
    cursor, mock_db = setup_mock_db([(10, 100), ("test-id",)])

    settings = SimpleNamespace(
        DAILY_CREDIT_BUDGET=50,
        MONTHLY_CREDIT_BUDGET=1000
    )

    with patch.object(service, "get_conn", return_value=mock_db()):
        with patch.object(service, "get_settings", return_value=settings):
            result = service.record_usage(
                "contactout", 5, "test-user-id"
            )

    assert result["credits_used"] == 5
    assert result["daily_used"] == 15
    assert result["monthly_used"] == 105
    assert result["recorded"] is True

    # Confirm that the database advisory lock was requested.
    assert "pg_advisory_xact_lock" in cursor.execute.call_args_list[0][0][0]


def test_record_usage_rejects_budget_exceeded():
    _, mock_db = setup_mock_db([(49, 100)])

    settings = SimpleNamespace(
        DAILY_CREDIT_BUDGET=50,
        MONTHLY_CREDIT_BUDGET=1000
    )

    with patch.object(service, "get_conn", return_value=mock_db()):
        with patch.object(service, "get_settings", return_value=settings):
            with pytest.raises(service.BudgetExceededError):
                service.record_usage(
                    "contactout", 2, "test-user-id"
                )


def test_zero_credit_usage_is_not_recorded():
    result = service.record_usage("manual", 0, "test-user-id")

    assert result["credits_used"] == 0
    assert result["recorded"] is False
