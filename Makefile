.PHONY: install test demo migrate attacks artifacts docker
install:
	pip install -r requirements-dev.txt
test:
	PYTHONPATH=src python -m pytest -q
demo:
	PYTHONPATH=src python -m agentic_mcp assess --project sample_project --out outputs/run
migrate:
	PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --inject-faults
attacks:
	PYTHONPATH=src python -m agentic_mcp attacks
artifacts:
	PYTHONPATH=src python scripts/generate_artifacts.py
docker:
	docker build -t agentic-mcp-security . && docker run --rm agentic-mcp-security
