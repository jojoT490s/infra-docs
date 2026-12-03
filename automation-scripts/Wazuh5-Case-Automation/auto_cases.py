#!/usr/bin/env python3
"""
Wazuh findings -> Wazuh case metadata + DFIR-IRIS case management.

Wazuh and IRIS delivery are independent. A small SQLite queue records each
finding and tracks delivery to each destination separately. This allows an
IRIS delivery to be retried even after Wazuh case metadata has been updated.
"""

import json
import logging
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests
import urllib3
from requests.auth import HTTPBasicAuth


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

INDEXER_URL = os.getenv("INDEXER_URL", "").rstrip("/")
FINDINGS_INDEX = os.getenv("FINDINGS_INDEX", "wazuh-findings-v5-*")

if not INDEXER_URL:
    raise RuntimeError("INDEXER_URL is required. Configure your Wazuh Indexer endpoint.")

if not INDEXER_URL.startswith("https://"):
    raise RuntimeError("INDEXER_URL must use HTTPS.")


# Each destination has its own dry-run switch.
DRY_RUN = os.getenv("DRY_RUN", "1").strip() != "0"
IRIS_ENABLED = os.getenv("IRIS_ENABLED", "0").strip() == "1"
IRIS_DRY_RUN = os.getenv("IRIS_DRY_RUN", "1").strip() != "0"

MAX_CASES = int(os.getenv("MAX_CASES", "10"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "100"))
LOOKBACK_HOURS = int(os.getenv("LOOKBACK_HOURS", "24"))
CRITICAL_ONLY = os.getenv("CRITICAL_ONLY", "0").strip() == "1"
SCROLL_KEEPALIVE = os.getenv("SCROLL_KEEPALIVE", "2m")

CREDENTIALS_FILE = os.getenv(
    "CREDENTIALS_FILE", "/etc/wazuh-auto-cases.json"
)
IRIS_CONFIG = os.getenv(
    "IRIS_CONFIG", "/etc/wazuh-auto-cases-iris.json"
)
STATE_DB = os.getenv(
    "STATE_DB", "/var/lib/wazuh-auto-cases/delivery-state.sqlite3"
)
LOG_FILE = os.getenv("LOG_FILE", "/var/log/wazuh-auto-cases.log")

VERIFY_TLS = os.getenv("VERIFY_TLS", "0").strip() == "1"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("wazuh-auto-cases")
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ---------------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------------

def as_text(value):
    if value is None or isinstance(value, (dict, list)):
        return ""
    return str(value).strip()


def first_value(*values, default=None):
    for value in values:
        if value is not None and value != "":
            return value
    return default


def load_json_file(path, description):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read {description} {path}: {exc}") from exc


def classify_finding(source):
    """Use the same multiple-field severity detection as the original script."""
    vulnerability = source.get("vulnerability") or {}
    wazuh = source.get("wazuh") or {}
    wazuh_rule = source.get("wazuh_rule") or wazuh.get("rule") or {}
    standard_rule = source.get("rule") or {}

    values = [
        vulnerability.get("severity"),
        wazuh_rule.get("level"),
        standard_rule.get("level"),
        (source.get("wazuh") or {}).get("rule", {}).get("level"),
    ]
    normalized = {
        as_text(value).lower()
        for value in values
        if as_text(value)
    }

    if "critical" in normalized:
        return "critical"
    if "high" in normalized:
        return "high"
    return None


# ---------------------------------------------------------------------------
# Case construction - shared by Wazuh and IRIS
# ---------------------------------------------------------------------------

def build_case(hit, severity):
    source = hit.get("_source", {}) or {}

    vulnerability = source.get("vulnerability") or {}
    wazuh_data = source.get("wazuh") or {}
    wazuh_rule = (
        source.get("wazuh_rule")
        or wazuh_data.get("rule")
        or {}
    )
    standard_rule = source.get("rule") or {}
    event = source.get("event") or {}
    package = source.get("package") or {}

    agent = wazuh_data.get("agent") or {}
    host_data = source.get("host") or {}
    agent_host = agent.get("host") or {}

    cve = first_value(vulnerability.get("id"))

    rule_title = first_value(
        wazuh_rule.get("title"),
        wazuh_rule.get("description"),
        standard_rule.get("title"),
        standard_rule.get("description"),
        source.get("message"),
        event.get("action"),
        default="Security finding",
    )

    hostname = first_value(
        agent_host.get("hostname"),
        agent.get("name"),
        host_data.get("name"),
        source.get("hostname"),
        default="Unknown host",
    )

    title = (
        f"{cve} detected on {hostname}"
        if cve
        else f"{rule_title} on {hostname}"
    )

    description_parts = [
        f"DETECTION: {rule_title}",
        f"SEVERITY: {severity.upper()}",
        f"HOST: {hostname}",
    ]

    if cve:
        description_parts.append(f"CVE: {cve}")

    package_name = package.get("name")
    if package_name:
        description_parts.append(f"PACKAGE: {package_name}")

    package_version = package.get("version")
    if package_version:
        description_parts.append(f"PACKAGE VERSION: {package_version}")

    event_host = event.get("host") or {}
    host_os = event_host.get("os") or {}
    os_description = first_value(host_os.get("full"), host_os.get("name"))
    if os_description:
        description_parts.append(f"OPERATING SYSTEM: {os_description}")

    event_action = event.get("action")
    if event_action:
        description_parts.append(f"EVENT ACTION: {event_action}")

    vulnerability_score = vulnerability.get("score") or {}
    base_score = vulnerability_score.get("base")
    if base_score is not None:
        description_parts.append(f"CVSS BASE SCORE: {base_score}")

    scanner = vulnerability.get("scanner") or {}
    if scanner.get("source"):
        description_parts.append(f"DETECTION SOURCE: {scanner['source']}")
    if scanner.get("reference"):
        description_parts.append(f"REFERENCE: {scanner['reference']}")

    original_event = event.get("original")
    if original_event:
        description_parts.append(f"ORIGINAL EVENT:\n{original_event}")
    else:
        original_log = source.get("full_log") or source.get("message")
        if original_log:
            description_parts.append(f"ORIGINAL EVENT:\n{original_log}")

    mitre = wazuh_rule.get("mitre") or {}
    technique = mitre.get("technique") or {}
    if isinstance(technique, dict):
        technique_names = technique.get("name") or []
        technique_ids = technique.get("id") or []
        if isinstance(technique_names, str):
            technique_names = [technique_names]
        if isinstance(technique_ids, str):
            technique_ids = [technique_ids]
        mitre_values = technique_names + technique_ids
        if mitre_values:
            description_parts.append(
                "MITRE TECHNIQUES: " + ", ".join(str(x) for x in mitre_values)
            )

    description_parts.append(f"FINDING INDEX: {hit.get('_index')}")
    description_parts.append(f"FINDING ID: {hit.get('_id')}")
    description = "\n\n".join(description_parts)

    tags = ["auto-created", f"{severity}-severity"]
    if cve:
        tags.append("vulnerability")
    if str(event.get("action", "")).strip().lower() == "malware-detected":
        tags.append("malware")

    rule_tags = wazuh_rule.get("tags") or []
    if isinstance(rule_tags, list):
        tags.extend(str(tag) for tag in rule_tags)
    elif rule_tags:
        tags.append(str(rule_tags))
    tags = list(dict.fromkeys(tags))

    wazuh_payload = {
        "findings": [
            {
                "_id": hit.get("_id"),
                "_index": hit.get("_index"),
                "case": {
                    "title": title,
                    "description": description,
                    "status": "active",
                    "severity": severity,
                    "priority": "urgent" if severity == "critical" else "high",
                    "tlp": "TLP:AMBER",
                    "tags": tags,
                },
            }
        ]
    }

    return wazuh_payload, title, description


# ---------------------------------------------------------------------------
# Finding discovery - retains the original broad severity query
# ---------------------------------------------------------------------------

def build_search_query():
    severity_clause = (
        {"term": {"vulnerability.severity": "Critical"}}
        if CRITICAL_ONLY
        else {
            "bool": {
                "should": [
                    {"terms": {"vulnerability.severity": ["High", "Critical", "high", "critical"]}},
                    {"terms": {"wazuh_rule.level": ["high", "critical", "High", "Critical"]}},
                    {"terms": {"wazuh.rule.level": ["high", "critical", "High", "Critical"]}},
                    {"terms": {"rule.level": ["high", "critical", "High", "Critical"]}},
                ],
                "minimum_should_match": 1,
            }
        }
    )

    return {
        "size": BATCH_SIZE,
        "track_total_hits": True,
        "sort": [
            {"@timestamp": {"order": "desc", "unmapped_type": "date"}},
            {"_id": {"order": "asc"}},
        ],
        "query": {
            "bool": {
                "filter": [
                    severity_clause,
                    {
                        "range": {
                            "@timestamp": {
                                "gte": f"now-{LOOKBACK_HOURS}h"
                            }
                        }
                    },
                ],
                "must_not": [
                    {"exists": {"field": "case.status"}},
                    {"exists": {"field": "wazuh.case.status"}},
                ],
            }
        },
    }


def discover_findings(session):
    search_url = (
        f"{INDEXER_URL}/{FINDINGS_INDEX}/_search"
        f"?scroll={SCROLL_KEEPALIVE}"
    )
    scroll_id = None
    selected = []
    total_reported = 0

    try:
        response = session.post(
            search_url,
            json=build_search_query(),
            timeout=60,
        )
        response.raise_for_status()
        result = response.json()

        total = result.get("hits", {}).get("total", 0)
        total_reported = total.get("value", 0) if isinstance(total, dict) else total

        scroll_id = result.get("_scroll_id")
        hits = result.get("hits", {}).get("hits", [])

        while hits and len(selected) < MAX_CASES:
            for hit in hits:
                source = hit.get("_source", {}) or {}
                severity = classify_finding(source)

                if severity is None:
                    continue
                if CRITICAL_ONLY and severity != "critical":
                    continue

                selected.append(hit)
                if len(selected) >= MAX_CASES:
                    break

            if len(selected) >= MAX_CASES or not scroll_id:
                break

            response = session.post(
                f"{INDEXER_URL}/_search/scroll",
                json={
                    "scroll": SCROLL_KEEPALIVE,
                    "scroll_id": scroll_id,
                },
                timeout=60,
            )
            response.raise_for_status()
            result = response.json()
            scroll_id = result.get("_scroll_id")
            hits = result.get("hits", {}).get("hits", [])

        log.info(
            "Indexer reports %s matching findings; selected %s High/Critical finding(s).",
            total_reported,
            len(selected),
        )
        return selected

    finally:
        if scroll_id:
            try:
                session.delete(
                    f"{INDEXER_URL}/_search/scroll",
                    json={"scroll_id": [scroll_id]},
                    timeout=10,
                )
            except requests.RequestException:
                log.warning("Could not clear Indexer scroll context.")


# ---------------------------------------------------------------------------
# Persistent delivery queue
# ---------------------------------------------------------------------------

def open_state_db():
    db_path = Path(STATE_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(str(db_path), timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=30000")

    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS delivery_queue (
            finding_key TEXT PRIMARY KEY,
            finding_index TEXT NOT NULL,
            finding_id TEXT NOT NULL,
            hit_json TEXT NOT NULL,
            wazuh_done INTEGER NOT NULL DEFAULT 0,
            iris_done INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    connection.commit()
    return connection


def enqueue_findings(db, hits):
    now = datetime.now(timezone.utc).isoformat()

    for hit in hits:
        finding_index = hit.get("_index")
        finding_id = hit.get("_id")
        if not finding_index or not finding_id:
            log.warning("Skipping finding without index or ID.")
            continue

        key = f"{finding_index}::{finding_id}"
        db.execute(
            """
            INSERT OR IGNORE INTO delivery_queue
            (finding_key, finding_index, finding_id, hit_json,
             wazuh_done, iris_done, created_at, updated_at)
            VALUES (?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (
                key,
                finding_index,
                finding_id,
                json.dumps(hit),
                now,
                now,
            ),
        )

    db.commit()


def pending_findings(db, limit, include_iris):
    # Always prioritize undelivered Wazuh updates so a backlog at IRIS
    # cannot prevent newly discovered findings from reaching Wazuh.
    if include_iris:
        sql = """
            SELECT * FROM delivery_queue
            WHERE wazuh_done = 0 OR iris_done = 0
            ORDER BY CASE WHEN wazuh_done = 0 THEN 0 ELSE 1 END,
                     created_at ASC
            LIMIT ?
        """
    else:
        sql = """
            SELECT * FROM delivery_queue
            WHERE wazuh_done = 0
            ORDER BY created_at ASC
            LIMIT ?
        """
    return db.execute(sql, (limit,)).fetchall()


def mark_destination_done(db, finding_key, destination):
    if destination not in {"wazuh", "iris"}:
        raise ValueError("Unknown delivery destination.")

    column = "wazuh_done" if destination == "wazuh" else "iris_done"
    now = datetime.now(timezone.utc).isoformat()

    db.execute(
        f"""
        UPDATE delivery_queue
        SET {column} = 1, updated_at = ?
        WHERE finding_key = ?
        """,
        (now, finding_key),
    )
    db.commit()


# ---------------------------------------------------------------------------
# Wazuh delivery
# ---------------------------------------------------------------------------

def update_wazuh(session, hit, payload, title, severity):
    finding_id = hit.get("_id")
    finding_index = hit.get("_index")

    if DRY_RUN:
        log.info(
            "WAZUH DRY RUN: WOULD UPDATE severity=%s index=%s id=%s title=%s",
            severity,
            finding_index,
            finding_id,
            title,
        )
        return False

    # Re-check the exact finding. If it already has case metadata, treat
    # Wazuh delivery as complete rather than attempting a duplicate update.
    check = session.post(
        f"{INDEXER_URL}/{requests.utils.quote(finding_index, safe='')}/_search",
        json={
            "size": 1,
            "query": {
                "bool": {
                    "filter": [{"ids": {"values": [finding_id]}}],
                }
            },
        },
        timeout=30,
    )
    check.raise_for_status()

    matching = check.json().get("hits", {}).get("hits", [])
    if not matching:
        log.error(
            "WAZUH RETRY REQUIRED: finding %s is no longer present in %s.",
            finding_id,
            finding_index,
        )
        return False

    current_source = matching[0].get("_source", {}) or {}
    if (
        current_source.get("case", {}).get("status")
        or current_source.get("wazuh", {}).get("case", {}).get("status")
    ):
        log.info(
            "WAZUH ALREADY PROCESSED: index=%s id=%s",
            finding_index,
            finding_id,
        )
        return True

    update_url = (
        f"{INDEXER_URL}/_plugins/_security_analytics/"
        "findings/_update"
    )
    response = session.put(update_url, json=payload, timeout=30)

    try:
        body = response.json()
    except ValueError:
        body = {}

    items = body.get("items", [])
    item = items[0] if items else {}
    item_status = item.get("status")

    failed_item = False
    if item_status is not None:
        try:
            failed_item = int(item_status) >= 300
        except (TypeError, ValueError):
            failed_item = True

    if (
        not response.ok
        or response.status_code == 207
        or failed_item
        or body.get("errors") is True
    ):
        log.error(
            "WAZUH UPDATE FAILED: index=%s id=%s HTTP=%s response=%s",
            finding_index,
            finding_id,
            response.status_code,
            response.text[:1500],
        )
        return False

    log.info(
        "WAZUH CASE METADATA UPDATED: severity=%s index=%s id=%s response=%s",
        severity,
        finding_index,
        finding_id,
        response.text[:500],
    )
    return True


# ---------------------------------------------------------------------------
# IRIS delivery
# ---------------------------------------------------------------------------

def load_iris_config():
    config = load_json_file(IRIS_CONFIG, "IRIS configuration")
    required = ["base_url", "api_key", "customer_id"]

    for field in required:
        if not config.get(field):
            raise ValueError(f"Missing {field} in IRIS configuration.")

    return config


def create_iris_session(config):
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json",
        }
    )
    session.verify = config.get("verify_tls", True)
    return session


def iris_reference(hit):
    return f"WAZUH:{hit.get('_index')}:{hit.get('_id')}"


def load_existing_iris_cases(session, base_url):
    response = session.get(
        f"{base_url.rstrip('/')}/manage/cases/list",
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()

    if body.get("status") != "success":
        raise RuntimeError(f"IRIS case listing failed: {body}")

    cases = body.get("data")
    if not isinstance(cases, list):
        raise RuntimeError("Unexpected IRIS case-list response.")

    return {
        str(case.get("case_soc_id"))
        for case in cases
        if case.get("case_soc_id")
    }


def create_iris_case(session, config, hit, severity, title, description):
    reference = iris_reference(hit)
    iris_severity = 6 if severity == "critical" else 5

    payload = {
        "case_name": title[:255],
        "case_description": description,
        "case_soc_id": reference,
        "case_customer": int(config["customer_id"]),
        "severity_id": iris_severity,
        "case_tags": f"Wazuh,{severity}",
    }

    if IRIS_DRY_RUN:
        log.info(
            "IRIS DRY RUN: WOULD CREATE severity=%s reference=%s title=%s",
            severity,
            reference,
            title,
        )
        return False

    response = session.post(
        f"{config['base_url'].rstrip('/')}/manage/cases/add",
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()

    if body.get("status") != "success":
        log.error(
            "IRIS CREATE FAILED: reference=%s response=%s",
            reference,
            str(body)[:1500],
        )
        return False

    log.info(
        "IRIS CASE CREATED: severity=%s reference=%s response=%s",
        severity,
        reference,
        str(body.get("data", {}))[:500],
    )
    return True


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if MAX_CASES < 1 or BATCH_SIZE < 1 or LOOKBACK_HOURS < 1:
        log.error("MAX_CASES, BATCH_SIZE and LOOKBACK_HOURS must be positive.")
        return 2

    credentials = load_json_file(CREDENTIALS_FILE, "Wazuh credentials")
    username = credentials.get("username")
    password = credentials.get("password")

    if not username or not password:
        log.error("Credentials file must contain username and password.")
        return 2

    wazuh = requests.Session()
    wazuh.auth = HTTPBasicAuth(username, password)
    wazuh.verify = VERIFY_TLS
    wazuh.headers.update({"Content-Type": "application/json"})

    iris = None
    iris_config = None
    existing_iris_refs = set()
    iris_ready = False
    db = None

    try:
        db = open_state_db()

        log.info("Wazuh mode: %s", "DRY RUN" if DRY_RUN else "LIVE UPDATE")
        log.info(
            "IRIS mode: %s",
            (
                "DISABLED"
                if not IRIS_ENABLED
                else ("DRY RUN" if IRIS_DRY_RUN else "LIVE CREATE")
            ),
        )
        log.info("Delivery state database: %s", STATE_DB)

        # IRIS initialization is deliberately isolated from Wazuh.
        if IRIS_ENABLED:
            try:
                iris_config = load_iris_config()
                iris = create_iris_session(iris_config)
                existing_iris_refs = load_existing_iris_cases(
                    iris,
                    iris_config["base_url"],
                )
                iris_ready = True
                log.info(
                    "IRIS connected. Existing case references loaded: %s",
                    len(existing_iris_refs),
                )
            except Exception as exc:
                log.error(
                    "IRIS initialization failed; Wazuh processing will continue. "
                    "IRIS deliveries remain queued for retry: %s",
                    exc,
                )
                if iris:
                    iris.close()
                    iris = None

        # Discover new eligible findings and persist them before delivery.
        discovered = discover_findings(wazuh)
        enqueue_findings(db, discovered)

        # Also process older queued findings, including findings already
        # updated in Wazuh but not yet delivered successfully to IRIS.
        rows = pending_findings(db, MAX_CASES, IRIS_ENABLED)
        log.info("Pending queued finding(s): %s", len(rows))

        for row in rows:
            finding_key = row["finding_key"]
            hit = json.loads(row["hit_json"])
            source = hit.get("_source", {}) or {}
            severity = classify_finding(source)

            if severity is None:
                log.error(
                    "Queued finding %s no longer has a recognizable severity; "
                    "leaving it queued for investigation.",
                    finding_key,
                )
                continue

            payload, title, description = build_case(hit, severity)

            # Destination 1: Wazuh. Its result does not control IRIS.
            if not row["wazuh_done"]:
                try:
                    if update_wazuh(
                        wazuh, hit, payload, title, severity
                    ):
                        if not DRY_RUN:
                            mark_destination_done(db, finding_key, "wazuh")
                except requests.RequestException as exc:
                    log.error(
                        "WAZUH REQUEST FAILED: index=%s id=%s error=%s",
                        row["finding_index"],
                        row["finding_id"],
                        exc,
                    )
                    if exc.response is not None:
                        log.error(
                            "WAZUH ERROR RESPONSE: HTTP=%s body=%s",
                            exc.response.status_code,
                            exc.response.text[:1500],
                        )

            # Destination 2: IRIS. A Wazuh failure does not block this.
            if not IRIS_ENABLED:
                continue

            if not iris_ready:
                log.warning(
                    "IRIS PENDING: reference=%s; IRIS is not ready this run.",
                    iris_reference(hit),
                )
                continue

            if row["iris_done"]:
                continue

            reference = iris_reference(hit)
            if reference in existing_iris_refs:
                log.info("IRIS DUPLICATE SKIPPED: reference=%s", reference)
                if not IRIS_DRY_RUN:
                    mark_destination_done(db, finding_key, "iris")
                continue

            try:
                created = create_iris_case(
                    iris,
                    iris_config,
                    hit,
                    severity,
                    title,
                    description,
                )
                if created:
                    existing_iris_refs.add(reference)
                    mark_destination_done(db, finding_key, "iris")
            except requests.RequestException as exc:
                log.error(
                    "IRIS REQUEST FAILED: reference=%s error=%s",
                    reference,
                    exc,
                )
                if exc.response is not None:
                    log.error(
                        "IRIS ERROR RESPONSE: HTTP=%s body=%s",
                        exc.response.status_code,
                        exc.response.text[:3000],
                    )
            except (ValueError, KeyError, TypeError, RuntimeError) as exc:
                log.error(
                    "IRIS PROCESSING FAILED: reference=%s error=%s",
                    reference,
                    exc,
                )

        # Report outstanding delivery work.
        outstanding = db.execute(
            """
            SELECT
                SUM(CASE WHEN wazuh_done = 0 THEN 1 ELSE 0 END) AS wazuh_pending,
                SUM(CASE WHEN iris_done = 0 THEN 1 ELSE 0 END) AS iris_pending
            FROM delivery_queue
            """
        ).fetchone()

        log.info(
            "Delivery queue status: Wazuh pending=%s; IRIS pending=%s.",
            outstanding["wazuh_pending"] or 0,
            outstanding["iris_pending"] or 0,
        )
        return 0

    except requests.RequestException as exc:
        log.error("Indexer request failed: %s", exc)
        if exc.response is not None:
            log.error("Indexer response: %s", exc.response.text[:1500])
        return 1
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        log.exception("Automation configuration or processing error: %s", exc)
        return 1
    finally:
        wazuh.close()
        if iris:
            iris.close()
        if db:
            db.close()


if __name__ == "__main__":
    sys.exit(main())
