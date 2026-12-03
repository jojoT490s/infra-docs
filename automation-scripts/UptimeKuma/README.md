# Uptime Kuma SSL Certificate Expiry Monitoring

A Python automation that monitors SSL/TLS certificate expiry across multiple Uptime Kuma instances and sends daily Discord notifications.

## Overview

The automation connects to multiple Uptime Kuma instances, retrieves their monitored URLs, identifies HTTPS endpoints and checks their SSL/TLS certificate expiration dates.

It sends Discord notifications when certificates have five or fewer days remaining, continuing daily alerts through the expiration date (Day 0).

## Features

- Connects to multiple Uptime Kuma instances.
- Retrieves monitored endpoints through the Uptime Kuma API.
- Identifies HTTPS monitors.
- Resolves domain names and checks SSL/TLS certificates.
- Calculates certificate expiry dates and remaining validity.
- Sends daily Discord status reports.
- Alerts on certificates approaching or reaching expiration.
- Continues reporting expired certificates while they remain detectable.

## Project Structure

- cert_monitor.py - Main monitoring automation.
- kuma_client.py - Uptime Kuma API integration.
- ssl_checker.py - SSL certificate expiry checker.
- notifier.py - Discord notification handler.
- config.example.py - Example configuration.
- requirements.txt - Python dependencies.
- test files - Supporting test scripts.

## Requirements

- Python 3
- Uptime Kuma instances and valid login credentials.
- Discord webhook.
- Network access for DNS resolution and HTTPS connections.

## Installation

Clone the repository:

    git clone https://github.com/jojoT490s/infra-docs.git

Navigate to the project:

    cd infra-docs/automation-scripts/UptimeKuma

Create a virtual environment:

    python3 -m venv venv
    source venv/bin/activate

Install dependencies:

    pip install -r requirements.txt

## Configuration

Copy the example configuration:

    cp config.example.py config.py

Edit config.py with your Uptime Kuma instance details, credentials and Discord webhook.

The default certificate expiry threshold is five days.

Never upload config.py or actual credentials to GitHub.

## Running the Automation

    python cert_monitor.py

The automation checks configured Uptime Kuma instances and sends Discord notifications.

## Scheduling

The script can be scheduled to run daily using cron.

Example: Run every day at 8:00 AM.

    0 8 * * * /path/to/venv/bin/python /path/to/UptimeKuma/cert_monitor.py

## Technologies

- Python
- Uptime Kuma API
- SSL/TLS
- DNS
- Discord Webhooks
