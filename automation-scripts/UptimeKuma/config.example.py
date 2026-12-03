# Example configuration for Uptime Kuma SSL monitoring.
# Copy this file to config.py and replace the placeholders.

UPTIME_KUMA_INSTANCES = [
    {
        "name": "Uptime Kuma Instance 1",
        "url": "https://uptime-kuma.example.com",
        "username": "YOUR_USERNAME",
        "password": "YOUR_PASSWORD"
    },
    {
        "name": "Uptime Kuma Instance 2",
        "url": "https://another-uptime-kuma.example.com",
        "username": "YOUR_USERNAME",
        "password": "YOUR_PASSWORD"
    }
]

# Alert when a certificate has this many days or fewer remaining.
EXPIRY_DAYS = 5

# Replace with your Discord webhook.
DISCORD_WEBHOOK = "YOUR_DISCORD_WEBHOOK"
