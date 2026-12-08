PY      ?= python3.14
REPO    ?= github.com/jpeckenpaugh/nexttext
HORIZON ?= 2026-12-08T23:59:59Z
COHORT  ?= cohorts/all-public-2026-12-06.txt
DB      ?= build/grail.db
LIMIT   ?= 10
MAX_SIZE_KB ?= 0
RESOLUTIONS ?= 3600s,86400s,172800s,604800s,2592000s,7776000s
JOBS    ?= 3

export PYTHONPATH := src

.PHONY: build build-all build-cohort test demo web web-cohort web1 review clean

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
		--jobs $(JOBS) \
		--fresh
	@if [ -d build/cache/jpeckenpaugh__ch.git ]; then \
		$(PY) -m grail arch anchors \
			--repo build/cache/jpeckenpaugh__ch.git \
			--from 66dc61a --to fb3f682 \
			--out docs/arch/ch/anchors.json \
			--cache-dir build/arch-cache; \
		$(PY) -m grail arch export \
			--repo build/cache/jpeckenpaugh__ch.git \
			--out web/data/arch/ch \
			--from 66dc61a --to fb3f682 \
			--cache-dir build/arch-cache; \
	fi
	$(PY) -m grail search --db $(DB) --data web/data
	$(PY) -m grail report --db $(DB) --repo $(REPO) --out docs/nexttext-report.md

# Single-repo build retained for debugging the original vertical slice.
web-cohort:
	rm -f $(DB)
	$(PY) scripts/crawl_first_public.py \
		--cohort-file cohorts/ecosystem-2026-12-06.txt \
		--horizon $(HORIZON) --db $(DB) --cache build/cache \
		--max-size-kb 100000 --resolutions "$(RESOLUTIONS)" \
		--export web/data --reports-dir docs/repos --jobs 1 --fresh
	$(PY) -m grail report --db $(DB) --repo $(REPO) --out docs/nexttext-report.md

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

build-all:
	$(PY) scripts/build.py --all

build-cohort:
	$(PY) scripts/build.py --cohort cohorts/ecosystem-2026-12-06.txt --max-size-kb 100000 --jobs 1

review:
	$(PY) scripts/review.py --db $(DB) --data web/data --json build/review.json

clean:
	rm -rf build
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
