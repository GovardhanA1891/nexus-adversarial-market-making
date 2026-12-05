PYTHON ?= python
IMAGE ?= nexus-mm:1.0.0
SEED ?= 9999

export PYTHONPATH := src

.RECIPEPREFIX := >

.PHONY: run demo test benchmark fusion robustness docker-build docker-run docker-test dashboard docker-dashboard

run: docker-build
>docker run --rm --entrypoint python $(IMAGE) -m mm.fusion_benchmark --seeds 1 --seed-start $(SEED) --output results/fusion_demo.json

demo:
>$(PYTHON) -m mm.cli --demo

test:
>$(PYTHON) -m pytest -q

benchmark:
>$(PYTHON) -m mm.benchmark --steps 5000 --seeds 5

fusion:
>$(PYTHON) -m mm.fusion_benchmark --seeds 1 --seed-start $(SEED) --output results/fusion_demo.json

robustness:
>$(PYTHON) -m mm.robustness_benchmark --seeds 20 --seed-start 120000 --output results/robustness_reproduced.json

docker-build:
>docker build -t $(IMAGE) .

docker-run:
>docker run --rm $(IMAGE)

docker-test:
>docker run --rm --entrypoint python $(IMAGE) -m pytest -q

dashboard:
>$(PYTHON) -m mm.server --host 127.0.0.1 --port 8000 --seed $(SEED)

docker-dashboard:
>docker run --rm -p 127.0.0.1:8000:8000 --entrypoint python $(IMAGE) -m mm.server --host 0.0.0.0 --port 8000 --seed $(SEED)