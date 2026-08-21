# Deployment

## Local

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
streamlit run app.py
```

Opens on <http://localhost:8501>. No credentials or API keys are required — the
app runs against the bundled price catalog and the built-in report analyst.

## Docker

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV CCA_LOG_LEVEL=INFO \
    CCA_CACHE_PATH=/tmp/price_cache.json
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
```

Point `CCA_CACHE_PATH` at a writable location. The app tolerates a read-only
filesystem — it logs a warning and skips persisting the price cache rather than
failing — but a writable path avoids re-fetching live prices on every restart.

## Streamlit Community Cloud

Point it at `app.py`. Add keys under **Settings → Secrets** if you want an LLM
narrative:

```toml
GEMINI_API_KEY = "..."
# or
ANTHROPIC_API_KEY = "..."
```

Neither is required. Without them the AI Report tab uses the built-in analyst,
which produces the same report structure from the same data.

## Live AWS pricing

Off by default. To enable:

```bash
export CCA_LIVE_PRICING=true
export AWS_ACCESS_KEY_ID=...      # or use an instance role
export AWS_SECRET_ACCESS_KEY=...
pip install boto3
```

The only IAM permission needed is read access to the public price list:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["pricing:GetProducts", "pricing:DescribeServices"],
    "Resource": "*"
  }]
}
```

This reads public price data only. It never touches your account's resources,
usage or billing data.

Users can also toggle live pricing per session from the sidebar. That choice is
held in session state rather than the process environment, so on a shared
deployment one viewer's toggle cannot change what another viewer sees.

## CI integration

Gate a deploy on projected spend:

```yaml
- name: Check projected AWS spend
  run: |
    pip install -r requirements.txt
    python -m cloud_cost_analyzer check --profile infra/usage.json --budget 5000
```

Exit code 3 means over budget, and the step prints the cheapest path back under
it. Exit code 2 means the profile could not be read.

Attach a report to a release:

```yaml
- run: python -m cloud_cost_analyzer report --format markdown -o cost-report.md
- uses: actions/upload-artifact@v4
  with:
    name: cost-report
    path: cost-report.md
```

## Operational notes

**Memory.** Analyses are cached by profile content with `max_entries=64`; each is
a few hundred KB. A long-running instance settles around 100-200 MB.

**Concurrency.** Streamlit isolates session state per browser session. The
analysis cache is shared and keyed on profile content, so concurrent users with
identical inputs safely share one computation.

**Health check.** `GET /_stcore/health` returns 200 once the server is ready.

**Logs.** Set `CCA_LOG_LEVEL=DEBUG` to trace pricing resolution and rule
evaluation. Pricing fallbacks and rule failures log at WARNING with the reason
attached.

**Failure behaviour.** A per-tab error boundary means a view that raises shows an
inline error while the rest of the app keeps working. Check the logs for the
traceback; the UI shows only the message.
