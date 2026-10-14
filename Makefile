.PHONY: help install generate-samples ingest run-api run-worker test eval docker-up docker-down clean

PYTHON ?= python

help:
	@echo "=========================================================================="
	@echo "  Distributed Document Ingestion + RAG Pipeline Command Center"
	@echo "=========================================================================="
	@echo "  make install           Install Python dependencies"
	@echo "  make generate-samples  Generate synthetic sample PDF documents"
	@echo "  make ingest            Ingest sample PDFs through the pipeline"
	@echo "  make run-api           Start FastAPI REST API server (port 8000)"
	@echo "  make run-worker        Start distributed background ingestion worker"
	@echo "  make test              Execute complete unit & integration test suite"
	@echo "  make eval              Run Golden Dataset evaluation & RAG Triad benchmarks"
	@echo "  make docker-up         Launch local stack (FastAPI + Worker + Neo4j) via Docker"
	@echo "  make docker-down       Stop and clean up Docker containers and volumes"
	@echo "  make clean             Remove temporary artifacts, pycache, and test caches"
	@echo "=========================================================================="

install:
	$(PYTHON) -m pip install -r requirements.txt

generate-samples:
	$(PYTHON) scripts/generate_sample_pdfs.py

ingest:
	$(PYTHON) scripts/ingest_samples.py

run-api:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run-worker:
	$(PYTHON) -m app.workers.ingestion_worker

test:
	pytest -v tests/

eval:
	$(PYTHON) -m app.evaluation.evaluator

docker-up:
	docker compose up --build -d

docker-down:
	docker compose down -v

clean:
	rm -rf .pytest_cache htmlcov .coverage __pycache__ */__pycache__ */*/__pycache__
