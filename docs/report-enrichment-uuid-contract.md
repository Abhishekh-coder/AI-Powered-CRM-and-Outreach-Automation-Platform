# Issue report: Enrichment endpoint rejects valid UUID lead IDs

## Summary

**Domain:** Backend API (affects the FE-16 Enrichment Queue)  
**Severity:** High — blocks enrichment requests for valid database lead IDs.  
**Inspected upstream commit:** `e962ade20cdbe9340ce81c89fc935c8538ba3af7`  
**Scope:** Report only. No application code or database changes.

The enrichment endpoint attempts to convert the lead identifier to an integer even though persisted opportunity identifiers are UUIDs. Consequently, a valid UUID containing hyphens raises a Python `ValueError` before the enrichment service is called.

## Exact location and evidence

- [`backend/app/api/v1/enrichment.py:17-33`](https://github.com/325103237019thanuja-ui/AI-Powered-CRM-and-Outreach-Automation-Platform/blob/e962ade20cdbe9340ce81c89fc935c8538ba3af7/backend/app/api/v1/enrichment.py#L17-L33): `enrich_contact()` handles `POST /leads/{id}/enrich`. At line 26 it executes:

  ```python
  lead_id = int(id)
  ```

- [`backend/app/api/v1/enrichment.py:40-44`](https://github.com/325103237019thanuja-ui/AI-Powered-CRM-and-Outreach-Automation-Platform/blob/e962ade20cdbe9340ce81c89fc935c8538ba3af7/backend/app/api/v1/enrichment.py#L40-L44): the handler maps `ValueError` to HTTP 422, passing the exception text as the response detail.
- [`database/migrations/003_opportunities_contacts.sql:6-8`](https://github.com/325103237019thanuja-ui/AI-Powered-CRM-and-Outreach-Automation-Platform/blob/e962ade20cdbe9340ce81c89fc935c8538ba3af7/database/migrations/003_opportunities_contacts.sql#L6-L8): the actual opportunity schema defines the identifier as:

  ```sql
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  ```

- [`database/seeds/001_demo.sql:90-93`](https://github.com/325103237019thanuja-ui/AI-Powered-CRM-and-Outreach-Automation-Platform/blob/e962ade20cdbe9340ce81c89fc935c8538ba3af7/database/seeds/001_demo.sql#L90-L93): the repository supplies a concrete UUID opportunity with status `needs_enrichment`.
- [`backend/app/main.py:195-203`](https://github.com/325103237019thanuja-ui/AI-Powered-CRM-and-Outreach-Automation-Platform/blob/e962ade20cdbe9340ce81c89fc935c8538ba3af7/backend/app/main.py#L195-L203): the enrichment router is mounted under `/api/v1`.

## Reproduction procedure (not executed against a running server)

In a local development instance with the demo seeds loaded, authenticate as a researcher or administrator. Submit the following request using the normal application authentication mechanism:

```http
POST /api/v1/leads/b0000003-0000-0000-0000-000000000003/enrich
Content-Type: application/json

{"provider":"contactout","confirmed_credits":1}
```

Use a test instance only; do not initiate a paid provider lookup.

**Expected:** A valid UUID should pass identifier validation and reach enrichment processing, subject to normal authorization, provider, and credit checks.

**Result predicted from the inspected code:** `int(id)` raises `ValueError` for this UUID. The handler returns HTTP 422 before calling `enrich_lead()`. No provider lookup can occur along this failing path.

**Verification status:** Confirmed by static inspection of the endpoint, migration and demo seed at the commit above. The live HTTP request and integration tests were not executed.

## Impact

The real-mode Enrichment Queue cannot initiate enrichment for ordinary persisted UUID lead records through this endpoint. Valid lead identifiers can be rejected even when the frontend supplies the correct provider and approved credit count.

## Report-only boundary

This PR documents one existing identifier-contract defect. It does not change the endpoint, frontend, database schema, dependencies, or the FE-16 implementation. Remediation is deferred to the responsible backend owner.
