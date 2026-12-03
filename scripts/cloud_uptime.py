"""Set up public ATLAS uptime checks and email alerts using Cloud Monitoring.

Run `plan` offline first. Only `apply` changes cloud resources. Authentication
uses the current gcloud account; tokens and email addresses aren't saved locally.
"""

import argparse
import json
import re
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

DEFAULT_URL = "https://atlas-frontend-137413154615.europe-west1.run.app"
OWNER = {"managed_by": "atlas-uptime"}


def origin_host(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in ("", "/") or parsed.port not in (None, 443)):
        raise ValueError("Use a public HTTPS origin without a path, credentials or query.")
    return parsed.hostname


def check_configs(project, url):
    host = origin_host(url)
    checks = []
    for key, path, matcher in (
        ("homepage", "/", {"matcher": "CONTAINS_STRING", "content": "<title>ATLAS</title>"}),
        ("api-ready", "/readyz", {
            # EXACT_MATCH expects a JSON literal inside the API string field.
            # json.dumps adds the quotes for a string value, unlike numbers/bools.
            "matcher": "MATCHES_JSON_PATH", "content": json.dumps("ready"),
            "jsonPathMatcher": {"jsonPath": "$.status", "jsonMatcher": "EXACT_MATCH"},
        }),
    ):
        checks.append({
            "displayName": "ATLAS public " + key,
            "userLabels": OWNER,
            "monitoredResource": {"type": "uptime_url", "labels": {
                "project_id": project, "host": host,
            }},
            "httpCheck": {"requestMethod": "GET", "path": path, "port": 443,
                          "useSsl": True, "validateSsl": True,
                          "acceptedResponseStatusCodes": [{"statusValue": 200}]},
            "period": "300s", "timeout": "10s", "selectedRegions": ["USA"],
            "contentMatchers": [matcher],
        })
    return checks


def alert_policy(check, channel):
    # Count failed checker locations rather than averaging success/failure.
    # Two locations must remain failed for five minutes to reduce transient alerts.
    check_id = check["name"].rsplit("/", 1)[-1]
    return {
        "displayName": check["displayName"] + " unavailable",
        "userLabels": OWNER, "enabled": True, "combiner": "OR",
        "notificationChannels": [channel],
        "documentation": {"mimeType": "text/markdown", "content": (
            "ATLAS public availability check failed. Inspect the uptime-check details, "
            "Cloud Run request logs and Coordinator logs. /readyz checks the public proxy "
            "and Coordinator response; it does not run an experiment or probe databases. "
            "See infra/monitoring/README.md in the repository for investigation steps."
        )},
        "conditions": [{"displayName": "Two checker locations failing for 5 minutes",
                        "conditionThreshold": {
                            "filter": 'resource.type="uptime_url" AND '
                                      'metric.type="monitoring.googleapis.com/uptime_check/check_passed" '
                                      'AND metric.label.check_id=' + json.dumps(check_id),
                            "aggregations": [{"alignmentPeriod": "300s",
                                              "perSeriesAligner": "ALIGN_NEXT_OLDER",
                                              "crossSeriesReducer": "REDUCE_COUNT_FALSE",
                                              "groupByFields": ["resource.label.host"]}],
                            "comparison": "COMPARISON_GT", "thresholdValue": 1,
                            "duration": "300s", "trigger": {"count": 1},
                        }}],
        "alertStrategy": {"autoClose": "1800s", "notificationPrompts": ["OPENED", "CLOSED"]},
    }


class Monitoring:
    def __init__(self, project):
        self.project = project
        result = subprocess.run(["gcloud", "auth", "print-access-token"],
                                capture_output=True, text=True, check=True)
        self.token = result.stdout.strip()
        if not self.token:
            raise RuntimeError("gcloud did not return an access token.")

    def request(self, method, path, body=None):
        req = Request("https://monitoring.googleapis.com/v3/" + path,
                      data=None if body is None else json.dumps(body).encode(),
                      method=method, headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=30) as response:
                return json.load(response)
        except HTTPError as exc:
            # Preserve the server's diagnostic, not the request body or credentials.
            # Channel validation errors can repeat a recipient, so redact addresses.
            try:
                message = str(json.load(exc).get("error", {}).get("message", ""))
            except (ValueError, AttributeError):
                message = "No structured error message returned."
            message = re.sub(r"[^\s\"'<>@]+@[^\s\"'<>@]+", "[email redacted]", message)
            target = path.split("?")[0]
            raise RuntimeError(
                f"Monitoring API returned HTTP {exc.code} for {method} {target}: {message[:1200]}"
            ) from None

    def list(self, collection):
        items, token = [], None
        while True:
            suffix = "?" + urlencode({"pageToken": token}) if token else ""
            result = self.request("GET", f"projects/{self.project}/{collection}" + suffix)
            items.extend(result.get(collection, []))
            token = result.get("nextPageToken")
            if not token:
                return items


def upsert(api, collection, desired, fields):
    matches = [x for x in api.list(collection) if x.get("displayName") == desired["displayName"]]
    if len(matches) > 1:
        raise RuntimeError("Duplicate display names found; resolve them in Monitoring first.")
    if matches:
        current = matches[0]
        if current.get("userLabels", {}).get("managed_by") != OWNER["managed_by"]:
            raise RuntimeError("An unmanaged resource uses this name; it will not be changed.")
        # A check's monitored resource is immutable. Changing its host/project
        # needs a new check, rather than silently retaining the previous target.
        if collection == "uptimeCheckConfigs" and current.get("monitoredResource") != desired.get("monitoredResource"):
            raise RuntimeError("The existing check targets another resource; create a separately named check.")
        # PATCH only the mutable fields named in the mask; don't resend creation-only fields.
        desired = {key: value for key, value in desired.items() if key in fields.split(",")}
        desired["name"] = current["name"]
        return api.request("PATCH", current["name"] + "?" + urlencode({"updateMask": fields}), desired)
    return api.request("POST", f"projects/{api.project}/{collection}", desired)


def apply(api, url, email):
    # Create/reuse the notification channel before any checks. Re-running apply
    # updates the same named resources, including partial prior installations.
    channel = upsert(api, "notificationChannels", {
        "displayName": "ATLAS uptime email", "type": "email", "labels": {"email_address": email},
        "userLabels": OWNER, "enabled": True,
    }, "labels,enabled")
    for config in check_configs(api.project, url):
        check = upsert(api, "uptimeCheckConfigs", config,
                       "httpCheck,period,timeout,selectedRegions,contentMatchers")
        policy = upsert(api, "alertPolicies", alert_policy(check, channel["name"]),
                        "conditions,notificationChannels,documentation,enabled,alertStrategy")
        print("Configured:", check["name"], policy["name"])


def preflight(url, opener=urlopen):
    """Check both real responses without credentials, campaigns or database writes."""
    origin_host(url)
    for path in ("/", "/readyz"):
        with opener(url.rstrip("/") + path, timeout=15) as response:
            body = response.read(1024 * 1024).decode()
            if response.status != 200:
                raise RuntimeError("Expected HTTP 200 from " + path)
            if path == "/":
                valid = "<title>ATLAS</title>" in body
            else:
                valid = json.loads(body).get("status") == "ready"
            if not valid:
                raise RuntimeError("Unexpected response content from " + path)
        print("PASS:", path, "HTTP 200 and expected content")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "preflight", "apply", "status"))
    parser.add_argument("--project", default="atlas-513600")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--email", help="Recipient for apply only; never saved to repository files")
    args = parser.parse_args(argv)
    try:
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,61}[a-z0-9]", args.project):
            raise ValueError("Invalid project ID.")
        configs = check_configs(args.project, args.url)
        if args.action == "plan":
            print(json.dumps({"checks": configs, "examplePolicy": alert_policy(
                dict(configs[0], name=f"projects/{args.project}/uptimeCheckConfigs/CHECK_ID"),
                f"projects/{args.project}/notificationChannels/CHANNEL_ID")}, indent=2))
        elif args.action == "preflight":
            preflight(args.url)
        elif args.action == "apply":
            if not args.email or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", args.email):
                raise ValueError("apply requires a recipient via --email.")
            preflight(args.url)
            apply(Monitoring(args.project), args.url, args.email)
            print("Configuration saved. Check Monitoring for probe results and email delivery.")
        else:
            api = Monitoring(args.project)
            for collection in ("uptimeCheckConfigs", "alertPolicies", "notificationChannels"):
                for item in api.list(collection):
                    if item.get("userLabels", {}).get("managed_by") == OWNER["managed_by"]:
                        print(collection, item["name"], item["displayName"])
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, URLError) as exc:
        print("ERROR:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
