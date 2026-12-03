from kuma_client import get_monitors

monitors = get_monitors()

print(f"Found {len(monitors)} monitors")

for monitor in monitors[:5]:
    print(
        monitor["id"],
        monitor["name"],
        monitor["type"],
        monitor.get("url")
    )
