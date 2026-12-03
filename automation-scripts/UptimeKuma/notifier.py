import requests
from config import DISCORD_WEBHOOK


def send_discord(instance_name, expiring):

    if not DISCORD_WEBHOOK:
        print("Discord webhook not configured.")
        return

    # No certificates expiring
    if not expiring:

        message = (
            "✅ **SSL Certificate Status**\n\n"
            f"📍📍📍\n\n**{instance_name}**\n\n"
            "🎉 No certificates are expiring within the next **5 days**."
        )

    # Certificates expiring
    else:

        message = "🚨 **SSL Certificate Expiry Alert**\n\n"
        message += f"📍📍📍\n\n**{instance_name}**\n\n"
        message += f"**{len(expiring)} certificate(s) expire within 5 days**\n\n"

        for cert in expiring:
            message += (
                f"**{cert['name']}**\n"
                f"🌐 {cert['url']}\n"
                f"📅 Expires: {cert['expiry'].strftime('%Y-%m-%d')}\n"
                f"⏳ Days Left: **{cert['days_left']}**\n\n"
            )

    print(f"\nSending Discord notification for {instance_name}...")

    try:
        response = requests.post(
            DISCORD_WEBHOOK,
            json={"content": message},
            timeout=10
        )

        print(f"Discord HTTP Status: {response.status_code}")

        if response.status_code == 204:
            print(f"✅ Discord notification sent for {instance_name}.")
        else:
            print(f"❌ Discord error: {response.status_code}")
            print(response.text)

    except Exception as e:
        print(f"❌ Exception while sending Discord notification: {e}")
