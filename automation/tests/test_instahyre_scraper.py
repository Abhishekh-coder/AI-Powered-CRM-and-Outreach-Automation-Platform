"""
Offline Unit Tests for Instahyre Scraper (BE-70).

Exercises InstahyreScraper HTML parsing, field normalization, missing/optional
field handling, BaseScraper error/rate-limit resilience, and registry discovery
using an offline HTML fixture with zero live network or database calls.
"""

import inspect
from pathlib import Path
import sys
from unittest.mock import MagicMock, patch

import httpx
import pytest

# Ensure repository root is importable
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from automation.scrapers.base import (  # noqa: E402
    AccessDeniedError,
    BaseScraper,
    NetworkTimeoutError,
    RateLimitedError,
    SelectorNotFoundError,
)
from automation.scrapers.registry import (  # noqa: E402
    _SCRAPER_CLASS_MAP,
    get_scraper_class,
    is_source_approved,
    load_registry_from_db,
    run_scraper,
)
from automation.scrapers.sources.instahyre import (  # noqa: E402
    DEFAULT_BASE_URL,
    SOURCE_NAME,
    InstahyreScraper,
)

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "instahyre_sample.html"


def _load_fixture_html() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")


def _make_db_conn(rows):
    mock_cursor = MagicMock()
    mock_cursor.__enter__ = lambda s: s
    mock_cursor.__exit__ = MagicMock(return_value=False)
    mock_cursor.fetchall.return_value = rows

    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cursor
    return mock_conn


class TestInstahyreScraperStructure:
    def test_subclasses_base_scraper(self):
        assert issubclass(InstahyreScraper, BaseScraper)
        assert not inspect.isabstract(InstahyreScraper)

    def test_default_initialization(self):
        scraper = InstahyreScraper()
        assert scraper.source_id == SOURCE_NAME
        assert scraper.base_url == DEFAULT_BASE_URL


class TestInstahyreOfflineFixtureParsing:
    def test_parses_all_valid_cards_and_skips_malformed_card(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())

        # 4 valid cards + 1 malformed card (skipped)
        assert len(results) == 4

    def test_extracts_organization_name_title_and_description(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())
        first = results[0]

        assert first["organization_name"] == "PixelCraft Labs"
        assert first["title"] == "Junior Python Developer"
        assert "FastAPI and PostgreSQL" in first["description"]

    def test_extracts_and_normalizes_experience(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())

        assert results[0]["experience_min"] == 0
        assert results[0]["experience_max"] == 2
        assert results[1]["experience_min"] == 0
        assert results[1]["experience_max"] == 0
        assert results[2]["experience_min"] == 1
        assert results[2]["experience_max"] == 1

    def test_extracts_and_normalizes_salary(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())

        assert results[0]["salary_text"] == "₹ 6 - 10 LPA"
        assert results[1]["salary_text"] == "₹ 25,000 / month"
        # "Not Disclosed" contains no numeric value -> None via normalize_salary()
        assert results[2]["salary_text"] is None

    def test_extracts_and_normalizes_location(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())

        assert results[0]["location"] == "Bengaluru"
        assert results[1]["location"] == "Mumbai (Remote)"
        assert results[2]["location"] == "Delhi Ncr (Hybrid)"

    def test_extracts_absolute_and_resolved_source_urls(self):
        scraper = InstahyreScraper(base_url="https://www.instahyre.com/search-jobs/")
        results = scraper.parse(_load_fixture_html())

        assert results[0]["source_url"] == (
            "https://www.instahyre.com/job-1001-junior-python-developer-at-pixelcraft-labs/"
        )
        assert results[1]["source_url"] == (
            "https://www.instahyre.com/job-1002-frontend-intern-at-cloudmint-ai/"
        )

    def test_sets_fixed_source_name_instahyre(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())

        assert all(item["source_name"] == "instahyre" for item in results)

    def test_handles_missing_optional_fields_gracefully(self):
        scraper = InstahyreScraper()
        results = scraper.parse(_load_fixture_html())
        minimal = results[3]

        assert minimal["organization_name"] == "SeedSprout Ventures"
        assert minimal["title"] == "Software Engineer Trainee"
        assert minimal["source_url"] == (
            "https://www.instahyre.com/job-1004-software-trainee-at-seedsprout/"
        )
        assert minimal["description"] is None
        assert minimal["experience_min"] is None
        assert minimal["experience_max"] is None
        assert minimal["salary_text"] is None
        assert minimal["location"] is None
        assert minimal["source_name"] == "instahyre"

    def test_empty_html_returns_empty_list(self):
        scraper = InstahyreScraper()
        assert scraper.parse("") == []
        assert scraper.parse("   ") == []

    def test_explicit_empty_results_page_returns_empty_list(self):
        scraper = InstahyreScraper()
        html = '<div class="no-jobs">No jobs match your criteria.</div>'
        assert scraper.parse(html) == []


class TestInstahyreErrorAndRateLimitHandling:
    def test_selector_failure_saves_capped_snapshot_and_returns_empty(self, tmp_path):
        scraper = InstahyreScraper(snapshot_dir=str(tmp_path))
        unexpected_html = "<html><body><div>Unexpected layout change</div></body></html>"

        with patch.object(scraper, "human_delay", return_value=None), \
             patch.object(scraper, "fetch", return_value=unexpected_html):
            results = scraper.run()

        assert results == []
        snapshot_file = tmp_path / "instahyre_selector_failure.html"
        assert snapshot_file.exists()
        assert "Unexpected layout change" in snapshot_file.read_text(encoding="utf-8")

    def test_parse_raises_selector_not_found_when_markup_has_no_cards(self):
        scraper = InstahyreScraper()
        with pytest.raises(SelectorNotFoundError):
            scraper.parse("<html><body><p>Changed DOM</p></body></html>")

    def test_http_429_halts_scraper_and_prevents_subsequent_fetches(self):
        scraper = InstahyreScraper()
        mock_response = MagicMock(status_code=429, text="Too Many Requests")
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.get.return_value = mock_response

        with patch.object(scraper, "human_delay", return_value=None), \
             patch("automation.scrapers.sources.instahyre.httpx.Client", return_value=mock_client):
            first_run = scraper.run()
            second_run = scraper.run()

        assert first_run == []
        assert second_run == []
        assert scraper.is_rate_limited is True
        assert mock_client.get.call_count == 1

    def test_fetch_raises_rate_limited_and_access_denied_and_timeout(self):
        scraper = InstahyreScraper()

        resp_429 = MagicMock(status_code=429)
        client_429 = MagicMock()
        client_429.__enter__.return_value = client_429
        client_429.get.return_value = resp_429
        with patch("automation.scrapers.sources.instahyre.httpx.Client", return_value=client_429):
            with pytest.raises(RateLimitedError):
                scraper.fetch(DEFAULT_BASE_URL)

        resp_403 = MagicMock(status_code=403)
        client_403 = MagicMock()
        client_403.__enter__.return_value = client_403
        client_403.get.return_value = resp_403
        with patch("automation.scrapers.sources.instahyre.httpx.Client", return_value=client_403):
            with pytest.raises(AccessDeniedError):
                scraper.fetch(DEFAULT_BASE_URL)

        client_timeout = MagicMock()
        client_timeout.__enter__.return_value = client_timeout
        client_timeout.get.side_effect = httpx.ReadTimeout("timed out")
        with patch("automation.scrapers.sources.instahyre.httpx.Client", return_value=client_timeout):
            with pytest.raises(NetworkTimeoutError):
                scraper.fetch(DEFAULT_BASE_URL)

    def test_captcha_page_raises_access_denied_without_bypass(self):
        scraper = InstahyreScraper()
        with pytest.raises(AccessDeniedError):
            scraper.parse("<html><body>Please verify you are human - CAPTCHA required</body></html>")


class TestInstahyreRegistryIntegration:
    def test_instahyre_is_approved_and_registered_in_registry(self):
        assert is_source_approved("instahyre") is True
        assert _SCRAPER_CLASS_MAP["instahyre"] is InstahyreScraper

    def test_get_scraper_class_and_load_registry_from_db(self):
        conn = _make_db_conn([
            ("instahyre", "Instahyre", DEFAULT_BASE_URL, True, "healthy"),
        ])

        cls = get_scraper_class("instahyre", conn=conn)
        assert cls is InstahyreScraper

        live_registry = load_registry_from_db(conn)
        assert "instahyre" in live_registry
        assert live_registry["instahyre"]["scraper_cls"] is InstahyreScraper
        assert live_registry["instahyre"]["base_url"] == DEFAULT_BASE_URL

    def test_run_scraper_executes_instahyre_with_offline_fixture(self):
        conn = _make_db_conn([
            ("instahyre", "Instahyre", DEFAULT_BASE_URL, True, "healthy"),
        ])
        fixture_html = _load_fixture_html()

        with patch.object(InstahyreScraper, "human_delay", return_value=None), \
             patch.object(InstahyreScraper, "fetch", return_value=fixture_html):
            results = run_scraper("instahyre", conn=conn)

        assert len(results) == 4
        assert results[0]["source_name"] == "instahyre"
        assert results[0]["organization_name"] == "PixelCraft Labs"
