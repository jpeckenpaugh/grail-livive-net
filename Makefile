PY      ?= python3.14
REPO    ?= github.com/jpeckenpaugh/nexttext
HORIZON ?= 2026-11-06T23:59:59Z
DB      ?= build/grail.db

export PYTHONPATH := src

.PHONY: test demo web clean

test:
	$(PY) -m unittest discover -s tests -v

demo:
	rm -rf build
	$(PY) -m grail init --db $(DB)
	$(PY) -m grail add --db $(DB) --url $(REPO) --horizon $(HORIZON)
	$(PY) -m grail index --db $(DB) --resolution 7d
	$(PY) -m grail verify --db $(DB)
	$(PY) -m grail timeline --db $(DB) --resolution 7d
	$(PY) -m grail report --db $(DB) --repo $(REPO) --out docs/nexttext-report.md

# Build the deterministic static-site data from scratch:
# fresh DB -> ingest -> index at all six public resolutions -> verify -> export JSON.
web:
	rm -rf build
	$(PY) -m grail init --db $(DB)
	$(PY) -m grail add --db $(DB) --url $(REPO) --horizon $(HORIZON)
	$(PY) -m grail index --db $(DB) \
		--resolution 3600s \
		--resolution 86400s \
		--resolution 172800s \
		--resolution 604800s \
		--resolution 2592000s \
		--resolution 7776000s
	$(PY) -m grail verify --db $(DB)
	$(PY) -m grail export --db $(DB) --out web/data
	$(PY) -m grail report --db $(DB) --repo $(REPO) --out docs/nexttext-report.md

clean:
	rm -rf build
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
