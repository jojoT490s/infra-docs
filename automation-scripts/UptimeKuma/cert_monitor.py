from config import UPTIME_KUMA_INSTANCES, EXPIRY_DAYS
from kuma_client import get_monitors
from ssl_checker import check_certificate
from notifier import send_discord


for instance in UPTIME_KUMA_INSTANCES:

    print(f"\n========================================")
    print(f"Connecting to {instance['name']}...")
    print("========================================\n")

    try:
        monitors = get_monitors(
            instance["url"],
            instance["username"],
            instance["password"]
        )

    except Exception as e:
        print(f"Could not connect to {instance['name']}: {e}")
        continue

    print(f"Found {len(monitors)} monitors\n")

    expiring = []

    for monitor in monitors:

        if monitor.get("url") is None:
            continue

        url = monitor["url"]

        # Only HTTPS certificates
        if not url.startswith("https://"):
            continue

        print(f"Checking {monitor['name']}...")

        result = check_certificate(url)

        if result is None:
            continue

        if result["days_left"] <= EXPIRY_DAYS:

            expiring.append({
                "name": monitor["name"],
                "url": url,
                "days_left": result["days_left"],
                "expiry": result["expiry"]
            })

    print("\n------------------------------")

    if not expiring:
        print(f"No certificates expiring for {instance['name']}.")
    else:
        print(
            f"Found {len(expiring)} expiring certificate(s) "
            f"for {instance['name']}."
        )

    # Always send a daily Discord message
    send_discord(instance["name"], expiring)
