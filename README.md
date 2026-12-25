# CI Meter

See which private repositories are spending your GitHub Actions credit. Run one local dashboard for your personal account and the organizations you manage.

- Compare hosted minutes, self-hosted minutes, gross cost, discounts and actual charges this month and last month.
- Switch the daily chart between minutes and dollars. Select a day, sort repositories by credit used or charges, then open a repo to see its workflows and recent jobs.
- See which runner services on this machine are running and how much work each did. Nothing starts builds or changes your workflows.
- Get high-usage alerts by browser push or HTTP POST.

## Run locally

Install [uv](https://docs.astral.sh/uv/) and [GitHub CLI](https://cli.github.com/). Use a GitHub login with read access to your private repos and Actions. Check billing access for each account with the [usage report API](https://docs.github.com/en/rest/billing/usage). GitHub can require the broad `user` scope for personal reports. Review the permissions before granting them with `gh auth refresh -h github.com -s user`. Organization billing also depends on your role.

```sh
gh auth status
uv sync --locked
mkdir -p ~/.config/ci-meter
install -m 600 example.toml ~/.config/ci-meter/config.toml
# Edit the login, orgs, push contact and optional runner names in that file.
uv run --locked python server.py --config ~/.config/ci-meter/config.toml --state ~/.local/state/ci-meter
```

Open [CI Meter](http://127.0.0.1:8714/). The first scan can take time. The server polls GitHub about every five minutes, checks idle repos about every fifteen minutes and revisits history daily. Completed jobs are cached. Backfill is limited to 150 runs per pass, newest first. The app shows missing job counts and preserves the last report on failure. It pauses when API quota is low.

### Keep it private

This is a single-user service. It listens on loopback and has no login of its own. Only publish it behind an authenticated HTTPS proxy. Set `host` to the proxy hostname, preserve Host, strip the path prefix, and redirect the bare prefix to a trailing slash. All resources and the service worker use relative URLs. Anyone with access can see repo names, register a device and read billing data.

Keep config, state and backups outside the checkout. State includes private repo and job metadata, usage reports, browser subscriptions, the Web Push key and delivery timestamps. GitHub access stays with the signed-in CLI. No logs, source files or workflow artifacts are downloaded.

The sample systemd user unit expects a checkout in `~/workbench/ci-meter/app`, a synced virtual environment there, and private settings at `~/workbench/ci-meter/config.toml`. It serves port 9714. Copy the unit into `~/.config/systemd/user/`, run `systemctl --user daemon-reload` and `systemctl --user enable --now workbench-ci-meter`. Restart after changing settings.

## Read the numbers

GitHub reports are authoritative for hosted minutes and USD amounts. Each owner has a separate [included compute allowance](https://docs.github.com/en/billing/concepts/product-billing/github-actions). A dollar of credit buys different amounts of time on different [runner types](https://docs.github.com/en/billing/reference/actions-runner-pricing). At $0.006 per standard Linux minute, $12 buys 2,000 minutes and $18 buys 3,000. A minute on standard macOS costs $0.062. The credit column converts each repo's discount to Linux minutes. Paid minutes are approximated from the net share of each billing row.

- Only Actions compute billed in minutes is counted. Storage, taxes and other products are excluded. The separate other-usage panel reconciles charges outside the current private list, including repos that have changed visibility.
- Remaining credit is an estimate based on private repo discounts and the current plan. Shared compute products, other discounts, missing access and billing-cycle dates can affect it. Months follow UTC. Override plan names or enter a positive dollar allowance per owner in the config if needed. An unknown plan defaults to Free.
- If reports are unavailable, estimates use standard runner labels and rounded job times in start order. Unknown runners are excluded. Self-hosted time is measured separately and rounded per job. Job history can differ from billing due to reporting delays, retention, reruns or incomplete access. The runner status is the local systemd service state, independent of registration with GitHub.

## Notifications

Under **Alerts**, choose **Enable push** on each device and allow notifications. Use **Send test** to verify delivery. On iOS, first add the HTTPS page to your Home Screen. Supported push endpoints include Chrome, Firefox and Safari. Use your own HTTPS origin (such as `https://example.org`) or a `mailto:` address as the contact. For HTTPS contacts only the hostname is sent with the scheme. Private repo and workflow names may appear on the lock screen.

For HTTP delivery, set `webhook` to a trusted endpoint in the private config. Use HTTPS off the local machine. The server posts JSON like this and expects a 2xx response.

```json
{"key":"example/site/hour","title":"Review example/site","body":"68 hosted min in the past hour. Consider a local runner for checks."}
```

Defaults flag 80% allowance use, any overage, charges outside the private list, and repos with 60 hosted minutes in jobs started in the last hour, 240 in 24 hours or 500 reported this month. Recent thresholds use job telemetry before billing catches up. Hourly and daily alerts have a six-hour cooldown per rule and destination. Monthly alerts fire once per rule and destination. Failed deliveries are retried on the next sync while the condition holds. Review workload trust and runner isolation before changing where builds run.

## Test

```sh
uv run --locked python -m unittest -v
node test_web.cjs
```

Tests use synthetic data, a loopback webhook receiver and a mocked Web Push transport.
