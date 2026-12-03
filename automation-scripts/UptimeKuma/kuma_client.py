from uptime_kuma_api import UptimeKumaApi


def get_monitors(url, username, password):

    api = UptimeKumaApi(url)

    print("Current timeout:", api.timeout)

    api.login(username, password)

    return api.get_monitors()
