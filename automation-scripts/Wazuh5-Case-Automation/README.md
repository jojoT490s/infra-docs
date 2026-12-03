# Wazuh 5 Case Automation

Python automation for retrieving security findings from the Wazuh Indexer and integrating them with DFIR-IRIS for security case management.

## Features

- Retrieves security findings from the Wazuh Indexer.
- Supports configurable finding severity and lookback periods.
- Integrates with DFIR-IRIS for case management.
- Supports dry-run modes for safer testing.
- Uses SQLite for local automation state tracking.
- Supports configurable batch sizes and case limits.
- Provides configurable TLS verification.

## Requirements

- Python 3.10 or later
- Access to a Wazuh Indexer
- DFIR-IRIS instance (when IRIS integration is enabled)

## Installation

Install the required Python packages:

    pip install -r requirements.txt

## Configuration

The script uses environment variables for configuration:

| Variable | Purpose |
|---|---|
| INDEXER_URL | Wazuh Indexer endpoint |
| FINDINGS_INDEX | Security findings index |
| CREDENTIALS_FILE | Wazuh credentials JSON file |
| VERIFY_TLS | TLS certificate verification |
| IRIS_ENABLED | Enable or disable IRIS integration |
| IRIS_CONFIG | IRIS configuration JSON file |
| DRY_RUN | Enable general dry-run mode |
| IRIS_DRY_RUN | Enable IRIS dry-run mode |
| CRITICAL_ONLY | Process critical findings only |
| LOOKBACK_HOURS | Findings lookback period |
| BATCH_SIZE | Findings processed per batch |
| MAX_CASES | Maximum cases to process |
| SCROLL_KEEPALIVE | Indexer scroll-session duration |
| STATE_DB | SQLite state database path |
| LOG_FILE | Log file path |

Create your own configuration and credentials files before running the script. Never commit actual credentials, API tokens, private endpoints, or production configuration files to GitHub.

## Usage

Configure the required environment variables and JSON configuration files, then run:

    python3 auto_cases.py

Test with dry-run settings before enabling production case creation.

## Security

- Keep credentials and API tokens outside the repository.
- Do not commit production configuration files.
- Do not commit SQLite databases or logs.
- Verify TLS certificates in production.

## Dependencies

See requirements.txt.
