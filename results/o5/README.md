# O5 scenario 5: an injected slowdown fires the alert

Run on 7 December 2026, as described in [scenario 5 of the demonstration](../../docs/demonstration.md#5-an-injected-slowdown-fires-the-alert).

**The alert rule.** A Sentry metric monitor on the app's `pseudonymization_time` metric: p95 over 10 minutes, critical above 10,000 ms, with an e-mail alert. These are the `monitoring` values of `params.yaml` (`alert_window_minutes: 10`, `alert_p95_threshold_ms: 10000`).

**The test.** A second app on port 8502, at `c47a1cd`, with the delivered student (`PII_MODEL_DIR`), the demo backend, the app project's `SENTRY_DSN` and `PII_TEST_SLOWDOWN_SECONDS=12`. Five short fake prompts were sent between 11:24:36 and 11:25:47 CET. Each took 12.6 to 17.5 seconds from sending to the restored answer, because the app waits 12 seconds before detection.

**The result.** The monitor opened issue PYTHON-3 at 11:27 CET: "Critical: p95(pseudonymization_time) of application metrics in the last 10 minutes above 10000", with an evaluated p95 of 12,201.227 ms. The e-mail alert arrived.

![Sentry issue with the triggered condition](sentry-alert-issue.jpg)

![The monitor chart crossing the 10 s threshold](sentry-monitor-chart.jpg)

No prompt, answer or mapping value goes to Sentry, only the timing metric (see [docs/architecture.md](../../docs/architecture.md#monitoring)). The DSN is not in this repository.
