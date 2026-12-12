# Running the project on Windows

Every command below is for **PowerShell**, run from the project folder (the one with
`docker-compose.yml`). Use a short path without spaces, for example `D:\SQL-Agent`.

## 1. What you need

| Tool | Version | Notes |
|---|---|---|
| Windows | 10 22H2 or 11 | |
| Python | 3.11 or 3.12 | https://www.python.org/downloads/ (tick "Add python.exe to PATH") |
| Docker Desktop | 4.30 or newer, WSL 2 backend | only for the full platform (section 4) |
| Free disk | about 15 GB on the drive that holds Docker's disk image | see "Disk space" below |
| RAM for Docker | 8 GB (Settings > Resources) | Kafka, Spark, Airflow and PostgreSQL together |

**Disk space.** Docker Desktop keeps all images in one virtual disk, by default on drive C:
(`%LOCALAPPDATA%\Docker\wsl\disk\docker_data.vhdx`). If C: fills up, Docker fails with
"read-only file system" or "input/output error". To move it: Docker Desktop > Settings > Resources >
Advanced > **Disk image location** > choose a folder on another drive (for example `D:\DockerData`) >
Apply & restart.

## 2. Python environment (once)

```powershell
py -3.12 -m venv .venv
```
```powershell
.\.venv\Scripts\Activate.ps1
```
```powershell
python -m pip install --upgrade pip
```
```powershell
pip install -r requirements.txt
```
```powershell
pip install -e ".[api,ml,sandbox,dev]"
```

If `Activate.ps1` is blocked: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then try again.

## 3. Without Docker: agent, API, UI and tests

The agent uses a built-in SQLite demo database and the trained classifier in
`models/error_classifier`.

```powershell
$env:PYTHONPATH = "src"; python -m pytest -q
```
Expected: all tests pass; the Spark, Kafka and PostgreSQL tests are skipped without Docker / Java.

```powershell
streamlit run ui/streamlit_app.py
```
Opens http://localhost:8501 (agent + "ML Classifier Playground").

```powershell
$env:PYTHONPATH = "src"; uvicorn sql_agent.api.main:app --port 8000
```
Swagger UI: http://localhost:8000/docs. `GET /health` shows `ml_models` (`"ok"` for both models).

Re-train the classifier (about 1 minute, rewrites `models/error_classifier` and
`docs/reports/ml_evaluation.md`):
```powershell
$env:PYTHONPATH = "src"; python -m sql_agent.ml.train_classifier
```

## 4. The full platform with Docker

### 4.1 Configure (once)

```powershell
Copy-Item .env.example .env
```
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```
Open `.env` in a text editor and paste that value after `SILVER_SALT=`. `docker compose` refuses to
start until `SILVER_SALT` is set. Change the other passwords in `.env` if this is not a local demo.

### 4.2 Start

```powershell
docker compose up -d --build
```
The first build downloads and builds the images (Airflow + Java + Spark): allow 10-20 minutes.

```powershell
docker compose ps
```
Wait until every long-running service shows `healthy` (or `running` for those without a
healthcheck). `kafka-init`, `minio-init`, `sandbox-seed` and `airflow-init` must show `Exited (0)`.

| URL | What |
|---|---|
| http://localhost:8000/docs | API (agent) |
| http://localhost:8080 | Airflow (`admin` / `admin` unless changed in `.env`) |
| http://localhost:3000 | Grafana (`admin` / `admin` unless changed) |
| http://localhost:9090 | Prometheus (Status > Targets: all `UP`) |
| http://localhost:8081 | Kafka UI |
| http://localhost:9001 | MinIO console (`minioadmin` / `minioadmin` unless changed) |

### 4.3 Load data and run the pipeline

Send the 5,000 sample events through Kafka (validator -> `valid_events` -> Bronze):
```powershell
$env:PYTHONPATH = "src"; python -m sql_agent.events.producer --file data/samples/events.jsonl
```
Then in Airflow unpause and trigger **`sql_agent_pipeline`** (Silver -> mining -> Gold). The Grafana
dashboards fill from the Gold tables when it finishes.

### 4.4 Automatic checks

End-to-end (health, agent on PostgreSQL with the ML status, read-only roles, Kafka -> Bronze ->
Airflow -> Gold exactly once, Pushgateway metrics, re-run idempotency):
```powershell
$env:PYTHONPATH = "src"; python scripts/e2e_verify.py e2e
```
Recovery (kills Bronze and restarts the validator in the middle of a run; nothing may be lost or doubled):
```powershell
$env:PYTHONPATH = "src"; python scripts/e2e_verify.py recovery
```
Each prints PASS/FAIL per check and writes `data/logs/e2e_results.json` / `recovery_results.json`.

Tests that need the running stack:
```powershell
$env:PYTHONPATH = "src"; $env:SANDBOX_DB_URL = "postgresql://sandbox_ro:sandbox_ro@localhost:5432/sandbox"; python -m pytest -q tests/integration
```

### 4.5 Stop / reset

```powershell
docker compose down
```
Stops everything and keeps the data. To delete all data too (Kafka, MinIO, PostgreSQL, Airflow logs):
```powershell
docker compose down -v
```

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `required variable SILVER_SALT is missing a value` | set `SILVER_SALT` in `.env` (4.1) |
| `read-only file system`, `input/output error`, `no space left on device` | the disk with Docker's image is full: free space or move the disk image (section 1), then restart Docker Desktop |
| `port is already allocated` | another program uses that port (often 5432 or 8080): stop it, or change the left side of the port in `docker-compose.yml` |
| `/health` shows an ML model as not `ok` | the `.joblib` files are missing or were trained with another scikit-learn: re-train (section 3) |
| A service keeps restarting | `docker compose logs <service> --tail 100` |
| Airflow task fails | Airflow UI > the DAG > the red task > Logs |
