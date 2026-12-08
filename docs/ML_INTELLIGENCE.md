# ML intelligence engine (Layer 06)

The ML engine turns tenant-scoped industrial readings into bounded, auditable
observations. It is deliberately not an autonomous controller and it does not
depend on an LLM. Every finding states what was observed, what was calculated,
what the model output, which data quality limitations apply, and what remains
unknown.

## Boundaries

- Tenant identity comes only from the verified bearer session. Machine and tag
  filters are resolved against `organization_id`; no tenant id is accepted from
  a request header or query parameter.
- The engine reads numeric `sensor_readings` through `IndustrialDataAdapter`.
  It never reads another organization's rows.
- Inference is bounded by `ML_MAX_WINDOW_DAYS`, `ML_MAX_POINTS_PER_SERIES`,
  forecast horizons and training job batch size.
- No expensive training runs inside an HTTP request. `POST
  /api/v1/ml/models/{name}/train` queues a job; the `ml-training` cron task
  executes queued jobs.
- Supervised classification never invents a probability. Until the verified
  label pipeline meets the eligibility gate, the response is `not_trained` with
  `prediction: null` and `probability: null`.
- Findings are advisory. They are not maintenance orders, root-cause
  conclusions, remaining-useful-life estimates or safety instructions.

## Module layout

```text
backend/app/ml/
├── contracts.py      immutable data and finding contracts
├── adapter.py        organization-scoped sensor/production adapter
├── assessment.py     profiling, quality reports and suitability gates
├── methods.py        defensible method recommendation
├── features.py       leakage-safe numeric feature construction
├── anomaly.py        robust z-score, EWMA, Isolation Forest
├── forecasting.py    seasonal-naive, optional Holt-Winters, backtests
├── drift.py          PSI and KS drift monitoring
├── findings.py       finding lifecycle, dedupe, cooldown, suppression, feedback
├── artifacts.py      checksum-verified joblib artifact store
├── registry.py       model version registry and lifecycle
├── training.py       queued training jobs
├── inference.py      inference orchestration and provenance logs
└── synthetic.py      deterministic, labelled SYNTHETIC data generator
```

The API surface is in
`backend/app/api/v1/endpoints/ml_intelligence.py`. The frontend route is `/ml`
(`frontend/src/pages/ml-intelligence.tsx`) and the typed client is
`frontend/src/lib/api/ai.ts`.

## Data model

| Table | Purpose |
| --- | --- |
| `ml_models` | Versioned model registry. Organization-scoped, unique on `(organization_id, name, version)`, with scope, parameters, metrics, artifact path/checksum and lifecycle status |
| `ml_model_evaluations` | Backtests and evaluation metrics, including chronological flags and baseline metrics |
| `ml_model_reference_distributions` | Reference distributions used for drift comparison |
| `ml_training_jobs` | Queued/running/completed training jobs with progress and bounded configuration |
| `ml_inference_log` | Provenance for every inference attempt: request id, feature schema/hash, output, score, latency, status and error category |
| `ml_data_quality_reports` | Per-sensor quality reports with missing/duplicate/stuck/outlier evidence |
| `ml_findings` | Structured findings with evidence, confidence note, limitations, status, synthetic flag and dedupe key |
| `ml_finding_feedback` | Human feedback; never silently retrains a model |
| `ml_suppressed_findings` | Dedupe/cooldown counter for repeated findings |
| `ml_method_recommendations` | Why a method was recommended or refused |

All tables carry `organization_id`; repository and service queries are always
organization-scoped.

## Suitability before analysis

`assess_series` and `assess_production` return one of:

- `suitable`
- `partially_suitable`
- `insufficient_data`
- `unsupported_data`
- `invalid_data`

Checks include observation count, missing percentage, duplicate timestamps,
invalid numeric values, stuck/constant signals, variance, sampling interval,
trend and seasonality. A stuck signal is reported as a data-quality issue, not
as an anomaly. `POST /api/v1/ml/assessment` persists a quality report.

`POST /api/v1/ml/method-recommendations` recommends a defensible method from
the observed profile:

| Condition | Recommendation |
| --- | --- |
| Too few observations | Refuse; collect more history |
| Stuck or invalid data | Refuse; repair the sensor/data path |
| Anomaly objective, enough history | Robust z-score baseline |
| Forecast objective, enough history | Seasonal-naive baseline |
| Labelled rows below 200 or class counts below 20 | Refuse classification; return no probability |
| Existing validated model | Prefer the registered model, subject to checksum verification |

## Anomaly detection

- `robust_zscore`: median/MAD score with a fixed defensible threshold. It is
  cheap, explainable and useful for bounded industrial windows.
- `ewma`: exponentially weighted moving average deviation for gradual change.
- `isolation_forest`: scikit-learn `IsolationForest` trained on rolling numeric
  features. It requires an active registry version with a SHA-256 checksum.

`POST /ml/inference/anomaly` analyses every matching tag in the requested
scope, up to the adapter cap. It returns `sensors_analyzed`, a per-sensor
`results` array, aggregate `findings` and `anomaly_count`. A machine-level
request therefore does not silently stop at the first sensor.

Scores and flags are returned for the most recent bounded window. The API does
not claim a root cause. A finding includes the observed point, baseline,
threshold, method, window, data-quality counts and an explicit unknown list.

## Forecasting

`seasonal_naive` is always available and is the baseline. `holt_winters` is
used when `statsmodels` is installed. Every evaluation uses a chronological
holdout, never a random split. The response includes metrics, baseline metrics
and `accepted`. Prediction intervals are returned when the method supports
them; a missing interval is stated, not fabricated.

## Drift

`GET /api/v1/ml/drift/{machine_id}` compares a reference window with a current
window using population stability index (PSI) and a two-sample
Kolmogorov-Smirnov test. Drift is a monitoring flag, not evidence of a machine
fault and not an automatic retraining trigger. Small samples return
`insufficient_sample` and `drift: false`.

## Findings lifecycle

```text
open -> acknowledged -> resolved
```

- A finding is deduplicated by `(organization_id, finding_type, scope,
  dedupe_key)` within `ML_DEDUPE_WINDOW_MINUTES`.
- A cooldown of `ML_COOLDOWN_MINUTES` and a per-machine hourly cap suppress
  repeated noise; suppressed occurrences increment
  `ml_suppressed_findings`.
- `shadow` models log inference and may be suppressed without creating an
  operator-visible finding.
- Feedback values are `useful`, `false_alarm`, `already_known`,
  `requires_investigation` and `resolved`. Feedback informs review; it does not
  mutate the model or promote a version.
- Every acknowledgement, resolution and model lifecycle change writes to the
  tamper-evident audit chain.

## Model registry lifecycle

```text
trained -> shadow -> active -> retired
              \-> active
retired -> active (explicit rollback)
```

- Only one active version exists per organization, model name and scope.
- Promoting a new active version retires the previous active version.
- Rollback activates a previously validated version and retires the current
  active version.
- `ml_model_evaluations` records the evidence. `ml_model_reference_distributions`
  records the comparison distribution used by drift monitoring.
- Artifacts are stored under `ML_ARTIFACT_PATH`, outside the web root. The
  database stores a relative path and SHA-256 checksum. Loading a joblib
  artifact requires a checksum match; tampering returns a 400 and is logged.

## API

All routes are under `/api/v1` and require a bearer session. Route permissions
are enforced in `app/security/authorization.py` and again by endpoint
dependencies.

| Method | Path | Permission |
| --- | --- | --- |
| `POST` | `/ml/assessment` | `ml.read` |
| `POST` | `/ml/method-recommendations` | `ml.read` |
| `GET` | `/ml/data-quality/{machine_id}` | `ml.read` |
| `POST` | `/ml/inference/anomaly` | `ml.operate` |
| `POST` | `/ml/inference/forecast` | `ml.operate` |
| `POST` | `/ml/inference/classify` | `ml.operate` |
| `POST` | `/ml/inference/production` | `ml.operate` |
| `GET` | `/ml/findings` | `ml.read` |
| `GET` | `/ml/findings/{finding_id}` | `ml.read` |
| `POST` | `/ml/findings/{finding_id}/feedback` | `ml.operate` |
| `POST` | `/ml/findings/{finding_id}/acknowledge` | `ml.operate` |
| `POST` | `/ml/findings/{finding_id}/resolve` | `ml.operate` |
| `GET` | `/ml/models` | `ml.read` |
| `GET` | `/ml/models/{name}/versions` | `ml.read` |
| `GET` | `/ml/models/{name}/versions/{version}` | `ml.read` |
| `POST` | `/ml/models/{name}/train` | `ml.manage` |
| `POST` | `/ml/models/{name}/versions/{version}/promote` | `ml.manage` |
| `POST` | `/ml/models/{name}/versions/{version}/rollback` | `ml.manage` |
| `POST` | `/ml/models/{name}/versions/{version}/retire` | `ml.manage` |
| `GET` | `/ml/training-jobs/{job_id}` | `ml.read` |
| `GET` | `/ml/drift/{machine_id}` | `ml.read` |
| `GET` | `/ml/feedback/summary` | `ml.read` |
| `GET` | `/ml/overview` | `ml.read` |
| `GET` | `/ml/copilot/findings` | `ml.read` |
| `GET` | `/ml/health` | `ml.read` |

The Copilot contract (`/ml/copilot/findings`) is a stable, advisory-only
payload. It returns finding dictionaries plus `contract_version: "1.0"` and
`advisory_only: true`; Copilot must not treat a finding as a command.

## Scheduled execution

```bash
cd backend
source .venv/bin/activate
python -m app.tasks.cli run ml-training
```

Run it every minute (or every five minutes) from cron. The task processes a
bounded batch of queued jobs across tenants, commits each job result and records
errors. It does not run unbounded backfills.

Example cron entry:

```cron
* * * * * cd /home/USER/humisense/backend && .venv/bin/python -m app.tasks.cli run ml-training >> logs/ml-training.log 2>&1
```

## Synthetic data

The engine includes a deterministic generator and a seed command. Every record
is marked `data_origin=SIMULATED`, `synthetic=true`, and the UI labels it.

```bash
cd backend
python -m app.cli.ml_synthetic --organization-slug north-river --scenario mixed
```

Scenarios: `normal`, `drift`, `spikes`, `level_shift`, `missing`, `stuck`,
`duplicates`, `production_drop`, `mixed`. The generator includes ground truth
for tests and demos. Synthetic data must never be presented as real factory
performance.

## Configuration

| Variable | Default | Notes |
| --- | --- | --- |
| `ML_ARTIFACT_PATH` | `backend/var/ml-artifacts` | Outside the public web root; back up and restrict permissions |
| `ML_MAX_WINDOW_DAYS` | `90` | Maximum inference/training window |
| `ML_MAX_POINTS_PER_SERIES` | `20000` | Hard adapter cap |
| `ML_MIN_ANOMALY_POINTS` | `30` | Suitability floor |
| `ML_MIN_FORECAST_POINTS` | `30` | Chronological backtest floor |
| `ML_MIN_CLASSIFICATION_ROWS` | `200` | Classifier eligibility floor |
| `ML_DEDUPE_WINDOW_MINUTES` | `60` | Same-finding dedupe window |
| `ML_COOLDOWN_MINUTES` | `30` | Per-scope cooldown |
| `ML_MAX_FINDINGS_PER_MACHINE_HOUR` | `10` | Noise cap |
| `ML_FORECAST_HORIZON` | `24` | Default horizon |
| `ML_ISOLATION_FOREST_ESTIMATORS` | `100` | Bounded forest size |
| `ML_TRAINING_MAX_SECONDS` | `120` | Training budget for the worker |

## Tests

```bash
cd backend
.venv/bin/pytest -q tests/test_ml_intelligence.py
```

Coverage includes tenant isolation, suitability, anomaly findings and logs,
dedupe/suppression, chronological forecasting, production trend, classifier
gating, model lifecycle/audit/rollback, viewer/operator/admin permissions,
Isolation Forest training and checksum tampering, drift, quality detection and
synthetic reproducibility.

## Known limitations

- Isolation Forest has no ground-truth labels, so its anomaly rate is not a
  precision/recall estimate. Labelled validation is future work.
- Supervised classifiers remain gated; no classifier is registered until the
  verified label pipeline and chronological validation exist.
- Drift is monitoring only. It does not automatically retrain or promote.
- Production trend derives from tags whose names/metadata identify production
  and rejection counts. Sites with different tag conventions need a mapping.
- `ML_TRAINING_MAX_SECONDS` is a worker budget, not a hard preemption of an
  in-process scikit-learn fit. Keep series caps conservative on shared cPanel
  hosts.
- cPanel Passenger workers are not a distributed job queue. The training task
  is safe for small batches; large fleets should move training to a dedicated
  worker or managed job runner.
