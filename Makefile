PYTHON ?= python

export PYTHONPATH := src

.PHONY: demo test benchmark docker-build docker-run

demo:
	$(PYTHON) -m mm.cli --demo

test:
	$(PYTHON) -m pytest -q

benchmark:
	$(PYTHON) -m mm.benchmark --steps 5000 --seeds 5

docker-build:
	docker build -t nexus-mm:1.0.0 .

docker-run:
	docker run --rm nexus-mm:1.0.0