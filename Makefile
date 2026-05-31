.PHONY: help install run test eval-nlu eval-stateful clean lint format

help:
	@echo "memoryOS AI Commands:"
	@echo "  make install          - Install Python dependencies"
	@echo "  make run              - Start FastAPI server (auto-reload)"
	@echo "  make test             - Run all tests"
	@echo "  make eval-nlu         - Run NLU evaluation"
	@echo "  make eval-stateful    - Run stateful workflow evaluation"
	@echo "  make format           - Format code with black/isort (if available)"
	@echo "  make clean            - Remove __pycache__ and .pyc files"

install:
	pip install -r requirements.txt

run:
	python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

test:
	python -m pytest tests/ -v

eval-nlu:
	python evaluation/run_nlu_eval.py

eval-stateful:
	python evaluation/run_stateful_eval.py

format:
	@command -v black >/dev/null 2>&1 && black . || echo "black not installed, skipping"
	@command -v isort >/dev/null 2>&1 && isort . || echo "isort not installed, skipping"

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	@echo "Cleaned __pycache__ and .pyc files"

.DEFAULT_GOAL := help
