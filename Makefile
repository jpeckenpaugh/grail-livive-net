PY      ?= python3.14
REPO    ?= github.com/jpeckenpaugh/nexttext
HORIZON ?= 2026-12-06T23:59:59Z
COHORT  ?= cohorts/ecosystem-2026-12-06.txt
DB      ?= build/grail.db
LIMIT   ?= 10
MAX_SIZE_KB ?= 100000
RESOLUTIONS ?= 3600s,86400s,172800s,604800s,2592000s,7776000s

export PYTHONPATH := src

.PHONY: build test demo web web1 review clean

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

# Build the ecosystem cohort deterministically: ordered cohort file, one local
# clone per repo, six resolutions, 7d edges, verify, JSON export, reports.
# Only the DB is removed here so build/cache/*.git survives between runs; the
# crawler's --fresh flag still deletes/recreates the DB. Use `make clean` for a
# full wipe (DB + clone cache).
web:
	rm -f $(DB)
	$(PY) scripts/crawl_first_public.py \
		--cohort-file $(COHORT) \
		--horizon $(HORIZON) \
		--db $(DB) \
		--cache build/cache \
		--max-size-kb $(MAX_SIZE_KB) \
		--resolutions "$(RESOLUTIONS)" \
		--export web/data \
		--reports-dir docs/repos \
		--fresh
	$(PY) -m grail report --db $(DB) --repo $(REPO) --out docs/nexttext-report.md

# Single-repo build retained for debugging the original vertical slice.
web1:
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

build:
	$(PY) scripts/build.py

review:
	$(PY) scripts/review.py --db $(DB) --data web/data --json build/review.json

clean:
	rm -rf build
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
