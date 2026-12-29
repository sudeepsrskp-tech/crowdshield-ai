# AI_ML_EXPLANATION — ML Anomaly Detection v2 & NetworkX Graph Analysis

**Phase 8 Deliverable** | Beginner-friendly explanation of CrowdShield AI's anomaly pipeline, held-out evaluation, model versioning, responsible score interpretation, and graph analysis.

---

## 1. Plain-English Overview: What Machine Learning Actually Does Here

Think of an airport security scanner:
- The scanner does **not** convict anyone—it simply notices when luggage looks unusual compared to normal bags and asks a human officer to inspect it.
- Similarly, CrowdShield AI uses **Isolation Forest v2 (`iforest-v2-inr-6f`)** + **NetworkX relationship graphs** to highlight unusual donation patterns for an **administrator** to inspect.

### Why We Upgraded From ML v1 (`train_model.py`) to ML v2 (`fastapi_app/ml/`)
| Area | Legacy ML v1 (`ml_model.py`) | Upgraded ML v2 (`fastapi_app/ml/`) |
|---|---|---|
| **Currency Alignment** | Trained on hardcoded USD ranges (`$10–$50k`) | Built natively for **INR (`₹`)** using log-scaled rupee values & campaign ratios |
| **Feature Count & Safety** | 3 raw features (`amount`, `frequency`, `hour`) | 6 strictly validated behavioral features; zero PII or protected personal attributes |
| **Evaluation** | Trained on 100% of synthetic data; zero holdout test metrics | Stratified **75% train / 25% holdout test split** with zero scaler data leakage |
| **Calibration Honesty** | Returned raw score easily misread as fraud likelihood | Explicitly outputs `is_calibrated = False` + human-review disclaimer |
| **Graph Intelligence** | None (checked each donation in isolation) | Adds **NetworkX** bipartite donor-campaign graph signals |

---

## 2. Features Used (Zero Personal Characteristics)

Defined and validated in `backend/fastapi_app/ml/features.py` (`AnomalyFeatureInput`):
1. **`log_amount_inr`** (`log(1 + amount_inr)`): Compresses wide rupee gaps (`₹100` vs `₹5,00,000`) smoothly so massive outliers don't drown out subtle patterns.
2. **`amount_to_campaign_avg_ratio`**: Compares the gift size against that campaign's average donation size.
3. **`frequency_1h`**: Number of verified donations by this account within the past 60 minutes.
4. **`payment_failures_1h`**: Failed payment attempts within the past 60 minutes (card-testing signal).
5. **`account_changes_30m`**: Account password/profile changes within 30 minutes.
6. **`hour_of_day`** (`0–23`): Combined *only* with corroborating risk signals so an ordinary `₹500` midnight gift is never wrongly accused.

**Strictly Excluded:** Name, email, phone, address, city, country, bio, demographics, card numbers, and passwords.

---

## 3. Leakage-Free Training & Measured Holdout Baseline

In `backend/fastapi_app/ml/detector_v2.py` (`python -m fastapi_app.ml.trainer`):
1. Data is split first (`train_test_split(..., test_size=0.25, stratify=labels, random_state=42)`).
2. `StandardScaler` is fit **only on `X_train`**, then applied to `X_test`. *(Fitting the scaler on the entire dataset would leak test-set distributions into training!)*
3. `IsolationForest(n_estimators=150)` learns what typical crowdfunding looks like and isolates points requiring few random splits.

### Measured Synthetic Holdout Results (`iforest-v2-inr-6f`, `train_size=1012`, `test_size=338`)
*(Observed directly from `python -m fastapi_app.ml.trainer` against overlapping synthetic data—never evaluated on real production data yet.)*
- **Precision:** `0.973` (`36 / 37` flagged test cases were true anomalies; `1` innocent case flagged -> **why admin review matters!**)
- **Recall:** `0.9474` (`36 / 38` synthetic anomalies detected; `2` subtle anomalies missed -> **why graph + document checks matter!**)
- **F1 Score:** `0.96`
- **PR-AUC (`average_precision_score`):** `0.9972` *(Critical for imbalanced fraud data, where Accuracy alone looks misleadingly high!)*
- **False Positive Rate:** `0.0033` (`1 / 300` normal test rows)
- **Late-Night Small Normal Check:** `0 / 36` normal small late-night gifts (`<= ₹5,000`) falsely flagged.

---

## 4. NetworkX Relationship Graph (`graph_analyzer.py`)

Why look at relationships? Even if individual gifts are small (`₹1,000`), graph analysis models `donor:<id>` and `campaign:<id>` nodes to reveal:
- **`SELF_DONATION_PATTERN`**: Creator donating to their own campaign.
- **`HIGH_DONOR_CONCENTRATION`**: Top donor contributing `>= 80%` of funds when `2+` donors exist.
- **`SHARED_DONOR_CLUSTER`**: Two or more donors appearing together across multiple campaigns.

**Non-Negotiable Rule:** A graph cluster can be completely innocent (parents at the same school, family members, community clubs). Graph metrics are strictly investigative leads for `/api/v2/admin/campaigns/{id}/graph-risk`, never proof of guilt.
