# AI Supply Chain & Inventory Optimization System

An agentic supply-chain platform combining deterministic Python/SQL analytics (forecasting, inventory optimization, anomaly detection, supplier risk scoring) with a LangGraph + Groq LLM reasoning layer grounded in policy RAG (`pgvector`).

## Architecture Principle

- **Python / SQL handles the math** (no LLM-calculated stock numbers)
- **LLM + RAG handles the reasoning** (calls analytics tools, cites policy documents, explains actions)

## Tech Stack

- **Language:** Python 3.11
- **Backend / API:** FastAPI (REST API)
- **Database & Vector DB:** PostgreSQL + `pgvector`
- **Cache / State:** Redis
- **AI / Agentic Framework:** LangChain + LangGraph + Groq LLM
- **API Testing:** Postman
- **Version Control:** Git + GitHub
- **Dashboard:** Web-based Dashboard *(TBD: HTML/CSS/JS or React)*
- **Deployment:** PaaS *(TBD)*

## Project Structure

```text
app/
  api/         # FastAPI route handlers
  core/        # Config, DB session, Redis client
  models/      # SQLAlchemy ORM models
  schemas/     # Pydantic request/response schemas
  services/    # Deterministic analytics (forecasting, optimization, risk)
  agents/      # LangGraph multi-agent workflow and tools
  rag/         # Document ingestion and pgvector retriever
data/policies/ # Supply chain & procurement policy documents for RAG
docs/postman/  # Exported Postman collections & environments
scripts/       # Seed scripts and RAG ingestion scripts
tests/         # Unit and API tests
```

## Setup (Step-by-Step)

```powershell
# 1. Create virtual environment using Python 3.11
"C:\Users\barad\AppData\Local\Programs\Python\Python311\python.exe" -m venv .venv

# 2. Activate virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the API
uvicorn app.main:app --reload
```

Visit:
- Health check: `http://127.0.0.1:8000/health`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`
