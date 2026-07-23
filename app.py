import os
import uuid
from datetime import datetime, UTC
from typing import Optional

import boto3
from fastapi import FastAPI, HTTPException, Query
from mangum import Mangum
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text


AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
KNOWLEDGE_BASE_ID = os.getenv("KNOWLEDGE_BASE_ID")
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=1,
    max_overflow=2,
)

bedrock_agent_runtime = boto3.client(
    "bedrock-agent-runtime",
    region_name=AWS_REGION,
)

app = FastAPI(
    title="Banking Enterprise Tool Service",
    description="""
    Serverless Banking Tool Service for AgentCore Gateway.

    This service exposes banking tools backed by:
    - Neon Postgres for structured banking data
    - Amazon Bedrock Knowledge Base for policy RAG
    """,
    version="1.0.0",
)


class CreateCaseRequest(BaseModel):
    customer_id: str = Field(..., description="Customer ID")
    case_type: str = Field(
        ...,
        description="Case type such as transaction_dispute, fee_review, human_review"
    )
    summary: str = Field(..., description="Case summary")
    transaction_id: Optional[str] = Field("", description="Optional transaction ID")


class LoanPrecheckRequest(BaseModel):
    customer_id: str = Field(..., description="Customer ID")
    requested_amount: int = Field(..., description="Requested loan amount")


@app.get(
    "/health",
    operation_id="health_check",
    description="Check if the banking tool service is healthy."
)
def health_check():
    return {
        "status": "healthy",
        "service": "Banking Enterprise Tool Service",
    }


@app.get(
    "/customers/{customer_id}",
    operation_id="get_customer_profile",
    description="Get customer profile by customer ID."
)
def get_customer_profile(customer_id: str):
    with engine.begin() as conn:
        row = conn.execute(
            text("""
            SELECT *
            FROM customers
            WHERE customer_id = :customer_id
            """),
            {"customer_id": customer_id},
        ).mappings().first()

    if not row:
        raise HTTPException(status_code=404, detail="Customer not found")

    return {
        "status": "success",
        "customer": dict(row),
    }


@app.get(
    "/transactions/search",
    operation_id="search_transactions",
    description="Search customer transactions by keyword, merchant, category, or transaction ID."
)
def search_transactions(
    customer_id: str = Query(..., description="Customer ID"),
    query: str = Query(..., description="Search keyword such as late fee, City Electronics, TXN9004")
):
    search_value = f"%{query.lower()}%"

    with engine.begin() as conn:
        rows = conn.execute(
            text("""
            SELECT *
            FROM transactions
            WHERE customer_id = :customer_id
            AND (
                LOWER(description) LIKE :search_value
                OR LOWER(merchant) LIKE :search_value
                OR LOWER(category) LIKE :search_value
                OR LOWER(transaction_id) LIKE :search_value
            )
            ORDER BY txn_date DESC
            """),
            {
                "customer_id": customer_id,
                "search_value": search_value,
            },
        ).mappings().all()

    return {
        "status": "success",
        "count": len(rows),
        "transactions": [dict(row) for row in rows],
    }


@app.get(
    "/policies/search",
    operation_id="search_banking_policy",
    description="Search banking policy documents using Amazon Bedrock Knowledge Base."
)
def search_banking_policy(
    query: str = Query(..., description="Policy search query"),
    max_results: int = Query(3, description="Maximum number of retrieved chunks")
):
    if not KNOWLEDGE_BASE_ID:
        raise HTTPException(
            status_code=500,
            detail="KNOWLEDGE_BASE_ID environment variable is missing"
        )

    try:

        response = bedrock_agent_runtime.retrieve(
            knowledgeBaseId=KNOWLEDGE_BASE_ID,
            retrievalQuery={
                "text": query
            },
            retrievalConfiguration={
                "managedSearchConfiguration": {
                    "numberOfResults": max_results
                }
            },
        )
        results = []

        for item in response.get("retrievalResults", []):
            content = item.get("content", {})
            location = item.get("location", {})
            metadata = item.get("metadata", {})

            results.append({
                "text": content.get("text", ""),
                "score": item.get("score"),
                "location": location,
                "metadata": metadata,
            })

        return {
            "status": "success",
            "query": query,
            "knowledge_base_id": KNOWLEDGE_BASE_ID,
            "count": len(results),
            "results": results,
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Bedrock Knowledge Base retrieve failed: {str(error)}"
        )

@app.post(
    "/cases",
    operation_id="create_service_case",
    description="Create a banking service case such as transaction dispute, fee review, or human review."
)
def create_service_case(request: CreateCaseRequest):
    blocked_case_types = [
        "refund_approved",
        "fee_waived",
        "account_modified",
    ]

    if request.case_type in blocked_case_types:
        raise HTTPException(
            status_code=403,
            detail="Restricted action. Agent cannot approve refunds, waive fees, or modify accounts.",
        )

    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"

    with engine.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO service_cases
            (
                case_id,
                customer_id,
                case_type,
                summary,
                transaction_id,
                status,
                created_at
            )
            VALUES
            (
                :case_id,
                :customer_id,
                :case_type,
                :summary,
                :transaction_id,
                :status,
                :created_at
            )
            """),
            {
                "case_id": case_id,
                "customer_id": request.customer_id,
                "case_type": request.case_type,
                "summary": request.summary,
                "transaction_id": request.transaction_id or "",
                "status": "created",
                "created_at": datetime.now(UTC),
            },
        )

    return {
        "status": "success",
        "case": {
            "case_id": case_id,
            "customer_id": request.customer_id,
            "case_type": request.case_type,
            "summary": request.summary,
            "transaction_id": request.transaction_id,
            "status": "created",
            "next_action": "Banking operations team will review and update the customer.",
        },
    }


@app.get(
    "/cases/{customer_id}",
    operation_id="get_recent_customer_cases",
    description="Get recent service cases for a customer."
)
def get_recent_customer_cases(customer_id: str):
    with engine.begin() as conn:
        rows = conn.execute(
            text("""
            SELECT *
            FROM service_cases
            WHERE customer_id = :customer_id
            ORDER BY created_at DESC
            LIMIT 10
            """),
            {"customer_id": customer_id},
        ).mappings().all()

    return {
        "status": "success",
        "count": len(rows),
        "cases": [dict(row) for row in rows],
    }


@app.post(
    "/loans/pre-check",
    operation_id="check_loan_pre_eligibility",
    description="Check preliminary loan eligibility using customer profile data."
)
def check_loan_pre_eligibility(request: LoanPrecheckRequest):
    with engine.begin() as conn:
        row = conn.execute(
            text("""
            SELECT *
            FROM customers
            WHERE customer_id = :customer_id
            """),
            {"customer_id": request.customer_id},
        ).mappings().first()

    if not row:
        raise HTTPException(status_code=404, detail="Customer not found")

    customer = dict(row)

    pre_eligible = (
        customer["kyc_status"] == "verified"
        and customer["risk_segment"] in ["low", "medium"]
        and customer["credit_score"] >= 700
        and request.requested_amount <= customer["monthly_salary"] * 15
    )

    return {
        "status": "success",
        "requested_amount": request.requested_amount,
        "pre_eligible": pre_eligible,
        "credit_score": customer["credit_score"],
        "monthly_salary": customer["monthly_salary"],
        "risk_segment": customer["risk_segment"],
        "message": (
            "Customer appears pre-eligible for loan review."
            if pre_eligible
            else "Customer does not meet current pre-eligibility criteria."
        ),
        "important_note": "This is only a pre-check. Final approval requires underwriting.",
    }


handler = Mangum(app)
