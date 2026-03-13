# Credilio — Credit Approval System

Credilio is a robust, asynchronous backend service built to evaluate customer loan eligibility using historical financial data and intelligent credit scoring algorithms.

It automatically ingests large datasets, performs real-time mathematical risk assessments, and provides a clean RESTful interface for loan originations—all within a production-grade, containerized Docker ecosystem.

---

## 🎯 Project Overview

As part of a backend engineering assignment, this system was developed to handle the complete lifecycle of a credit application process. The system dynamically:
- Manages and registers customers.
- Ingests and processes large historical Excel datasets (`customer_data.xlsx` and `loan_data.xlsx`) asynchronously.
- Evaluates real-time loan eligibility based on strict business rules.
- Computes comprehensive credit scores from historical loan activity, EMIs paid, and debt volume.
- Calculates precise Equated Monthly Installments (EMIs) using compound interest maths.
- Processes and stores approved loans.

---

## 🛠 Tech Stack

| Technology | Purpose |
|------------|---------|
| **Python 3.11** | Core programming language offering strong typing and mathematical libraries. |
| **Django & DRF** | Rapid, secure API development with a powerful ORM and class-based views. |
| **PostgreSQL** | Relational database ensuring ACID compliance and relational integrity for financial data. |
| **Celery** | Distributed task queue for asynchronous background processing (e.g., Excel ingestion). |
| **Redis** | In-memory datastore acting as the high-speed message broker for Celery tasks. |
| **Pandas** | High-performance data manipulation library for reading, cleaning, and mapping Excel files. |
| **Docker & Compose** | Ensures consistent, reproducible, and isolated environments across development and production. |
| **Pytest** | Robust, scalable testing framework used to validate complex financial algorithms and API endpoints. |

---

## 🏗 System Architecture

The project adheres to Clean Architecture principles, ensuring that business rules are strictly separated from HTTP delivery mechanisms.

- **Modular Apps:** Features are isolated into domains (`customers`, `loans`, `ingestion`).
- **Service Layer (`services.py`, `finance.py`):** Fat models and thin views. All mathematical and credit algorithms reside purely in the service layer, keeping the REST controllers clean.
- **Background Workers:** Time-consuming operations (Data Ingestion) bypass the request/response cycle and are handed off to Celery workers.

**Architecture Flow:**
```mermaid
graph TD
    Client((Client)) -->|HTTP POST/GET| API[Django API / DRF]
    API --> Logic[Business Logic & Service Layer]
    Logic -->|Synchronous Reads/Writes| DB[(PostgreSQL)]
    Logic -.->|Async Task Dispatch| Q[Redis Broker]
    Q -.->|Consumes Job| Worker[Celery Background Worker]
    Worker -->|Parses Excel w/ Pandas| Excel[Excel Data Files]
    Worker -->|Bulk Inserts| DB
```

---

## 📂 Project Structure

```text
Credilio/
├── apps/
│   ├── customers/       # Customer models, serializers, views, and API tests
│   ├── loans/           # Loan algorithms, eligibility service, credit scoring
│   └── ingestion/       # Pandas parsing logic, Celery background tasks
├── config/              # Django settings, root URLs, WSGI/ASGI configurations
├── core/                # Reusable financial math utilities (finance.py)
├── data/                # Target directory for .xlsx ingestion files
├── docker-compose.yml   # Multi-container orchestration definitions
├── Dockerfile           # Multi-stage production image build instructions
├── requirements.txt     # Python dependencies
└── manage.py            # Django command-line utility
```

---

## 📥 Data Ingestion

To populate the database with historical data, the system utilizes an asynchronous, idempotent pipeline.

1. **`customer_data.xlsx`** and **`loan_data.xlsx`** are placed in the `/app/data/` volume.
2. An admin or automated script triggers the Celery chain `ingest_all_data.delay()`.
3. A **Celery Background Worker** picks up the task.
4. **Pandas** reads the files, normalizes the column headers, and scrubs invalid rows.
5. The worker inserts the data into **PostgreSQL** using `update_or_create` blocks. This ensures duplicate protection, allowing the job to be re-run safely without corrupting data.

---

## 🔌 API Endpoints

The API is fully documented via OpenAPI (`/api/schema/redoc/`). Below are the primary interaction points.

### 1. Register a new customer
`POST /api/register/`

**Request:**
```json
{
  "first_name": "John",
  "last_name": "Doe",
  "age": 28,
  "monthly_salary": 25000,
  "phone_number": 9876543210
}
```
**Response (201 Created):**
```json
{
  "customer_id": 101,
  "name": "John Doe",
  "age": 28,
  "monthly_salary": 25000,
  "approved_limit": 900000,
  "phone_number": 9876543210
}
```

### 2. Check Loan Eligibility
`POST /api/check-eligibility/`

**Request:**
```json
{
  "customer_id": 101,
  "loan_amount": 50000,
  "interest_rate": 14,
  "tenure": 12
}
```
**Response:**
```json
{
  "customer_id": 101,
  "approval": true,
  "interest_rate": 14,
  "corrected_interest_rate": 14,
  "tenure": 12,
  "monthly_installment": 4489.23
}
```

### 3. Create a Loan
`POST /api/create-loan/`
Creates a new loan if approved by the internal business rules. Returns `loan_id` and a `"loan_approved": true/false` flag.

### 4. View Loan Details
`GET /api/view-loan/{loan_id}/`
Retrieves comprehensive details of a loan and the associated customer details.

### 5. View Customer Loans
`GET /api/view-loans/{customer_id}/`
Returns a list of all active loans for a specific customer, dynamically calculating how many `repayments_left` exist for each.

---

## 🧮 Business Logic

### Credit Scoring Algorithm
A customer's credit score is calculated dynamically on-the-fly (0 to 100) based on:
1. **Repayment History:** Percentage of historical EMIs paid on time.
2. **Number of Loans:** Current active count vs closed.
3. **Loan Activity:** Date of the most recent loan origination.
4. **Loan Volume:** Total sum of all historical loans.
5. **Hard Overrides:** If a customer's `current_debt` > `approved_limit`, their score is forcefully set to `0`.

### Loan Approval Rules
- `score > 50` → **Approved**.
- `50 > score > 30` → **Approved**, but minimum interest rate enforced is **12%**.
- `30 > score > 10` → **Approved**, but minimum interest rate enforced is **16%**.
- `score < 10` → **Rejected**.
- **Salary Cap Guard:** If the new proposed EMI + all existing EMIs > 50% of `monthly_salary`, the loan is automatically **Rejected**.

*(EMI calculations are exactingly computed down to 2 decimal places using accurate Compound Interest mathematics within the `core.finance` module).*

---

## 🐳 Docker Setup

The entire stack is containerised for one-command deployment.

**Step 1. Build and Boot**
```bash
docker-compose up --build -d
```
*This command starts PostgreSQL, Redis, the Django API Server, and the Celery worker.*

**Step 2. (Optional) Manual Migrations**
*Migrations run automatically on boot via the entrypoint script. To run manually:*
```bash
docker-compose exec web python manage.py migrate
```

**Step 3. Execute Data Ingestion**
To parse the Excel files in the background:
```bash
docker-compose exec web python manage.py shell -c "from apps.ingestion.tasks import ingest_all_data; ingest_all_data.delay()"
```

**Step 4. Access the API**
The Django server is now alive.
- Read docs at: `http://localhost:8000/api/schema/redoc/`
- Test endpoints at: `http://localhost:8000/api/`

---

## 🧪 Testing

The codebase maintains strict reliability via `pytest`. This includes rigorous test suites covering mathematics (zero-division logic), credit algorithms, and full API integration layers.

To run the suite inside the Docker environment:
```bash
docker-compose exec web pytest
```

---

## 🛡 Assignment Requirement Compliance

This project successfully fulfills all defined internship criteria:
- [x] **Framework:** Built gracefully with Django REST Framework.
- [x] **Database:** PostgreSQL is utilized via Docker volumes.
- [x] **Data Ingestion:** Large Excel files are safely digested utilizing Pandas.
- [x] **Background Workers:** Celery cleanly handles Excel ingestion off the main thread.
- [x] **Containerization:** The stack boots immediately via a carefully layered `Dockerfile` and `docker-compose.yml`.
- [x] **REST APIs:** All 5 required API endpoints function fully according to the business specifications.

---

## 🚀 Future Improvements

To elevate this prototype to an enterprise production standard:
- **Authentication:** Implement JWT or OAuth2 specifically targeting client platforms to restrict endpoint access.
- **Caching:** Cache idempotent `GET /view-loan/{id}` responses in Redis to save query time.
- **Monitoring:** Attach Prometheus/Grafana or Sentry to log Celery worker timeouts or 500 errors.
- **PGBouncer:** Introduce a connection pooler in front of Postgres to prevent the Django ORM from exhausting connections under heavy load.
- **Rate Limiting:** Protect the ingestion triggers and registration endpoints against bot spam.
