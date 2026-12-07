# GRAIL Taxonomy (v0.2.0)

Status: current for the 89-repo cohort in `build/grail.db`, horizon
2026-12-06. The machine-readable source is `cohorts/taxonomy.json`; this file is
the human contract for it.

## Provenance

The livive.net `projects.json` categories and tags were used **only as
candidate evidence**. They are a portfolio catalogue with one category per
project, not a repository taxonomy. Every assignment below was checked against
the local bare clone: name, root tree, README, manifests, file types, and (for
the AI/ML group) model or training artifacts. Where the portfolio label was
kept, it is because the repository evidence agreed. Where it was replaced, the
override and reason are recorded in `docs/TAXONOMY_EVAL.md`.

No GitHub topics were available or used. Categories are editorial and current
in v0.2.0; tags are content-derived and will become temporal spans in the
backend. Neither is a claim about project quality or live status.

## Categories

Categories partition the corpus for top-level browsing. Every repo has exactly
one primary category; a repo may also have secondaries when a second browsing
path is materially useful. `uncategorized` is a reserved bucket, not one of the
eight top-level categories.

| # | Slug | Label | Definition | Intended navigation |
|---:|---|---|---|---|
| 1 | `games` | Games | Playable games, puzzles, game engines, and game-design sandboxes. | Find something to play or inspect; group genres and game experiments. |
| 2 | `ai-ml` | AI & Machine Learning | Models, training/inference pipelines, RAG, agents, RL environments, and MLOps. | Find model work, training/eval harnesses, and AI infrastructure. |
| 3 | `dev-tools` | Developer Tools | Developer utilities, parsers, data tooling, registries, crawlers, and workflow infrastructure. | Find tools that help build, verify, or operate other software. |
| 4 | `language-learning` | Language & Learning | Language tutors, conversation readers, translation assets, and vocabulary tools. | Find learner-facing language products and language data. |
| 5 | `vision-kinematics` | Vision & Kinematics | Computer vision, OCR, sign-language data, skeletal rigs, and robotics/kinematics. | Find visual perception, pose, sign-language, and motion work. |
| 6 | `web-apps` | Web Apps | Focused internal, business, productivity, and prototype web applications. | Find product-shaped apps and client/server prototypes. |
| 7 | `education` | Education & Explainers | Lessons, interactive teaching labs, technical publications, and long-form explainers. | Find teaching material and explanations of systems or AI. |
| 8 | `infrastructure` | Infrastructure & Experiments | Low-level runtimes, deterministic state machines, WASM/hypervisor work, emulators, and hardware simulations. | Find systems work that is not primarily an app or a game. |
| — | `uncategorized` | Uncategorized | No defensible primary category from repository evidence, or no artifact to classify. | Visible bucket; never a silent drop. |

Category labels are stable for v0.2.0. Renaming a label does not require
changing its slug. Adding a ninth top-level category is a taxonomy revision, not
a repo-level override.

## Tags

Tags cross-cut categories. A tag is a content observation at a 7d anchor, not an
editorial judgement. The backend must apply these rules to the tree, README, and
manifests **at that anchor**, not to the current checkout. A mention is scoped to
README, manifests, and root HTML; arbitrary docs and portfolio pages are not
scanned, to avoid pulling in links to other projects.

Facet `technique` describes implementation; `artifact` describes what the repo
produces; `platform` describes where it runs or how it is consumed.

| Facet | Slug | Label | Evidence rule |
|---|---|---|---|
| artifact | `article` | Article | Root README says essay/article/notes/publication, or the repo has no runnable source extensions and contains Markdown. |
| artifact | `dataset` | Dataset | Tracked `.csv`/`.tsv`, or README/manifest contains `dataset` or `corpus`. |
| artifact | `demo` | Demo | Root `index.html`, a `demos/` directory, or README contains `live demo` / `play now`. |
| artifact | `library` | Library | `lib.rs` or a Cargo `[lib]`, a package build in `pyproject.toml`, or README says library/toolkit. |
| artifact | `model` | Model | Tracked `.onnx`/`.pt`/`.pth`/`.safetensors`, or README/manifest says trained model, neural network, weights, checkpoint, LLM, or transformer. |
| artifact | `tool` | Tool | README says toolkit, developer tool, CLI, or utility; or a CLI entry point / `bin/` is present. |
| platform | `browser` | Browser | Root `index.html` or a browser-targeted HTML asset. |
| platform | `cli` | CLI | README says CLI/command-line/terminal, or a console script / `bin/` entry point exists. |
| platform | `edge` | Edge / Offline | README says edge, local-first, or offline-capable. |
| platform | `server` | Server | FastAPI/Uvicorn/Flask/Express/Fastify dependency or manifest, or README says backend service, REST/JSON API, or server-side. |
| technique | `asl` | ASL / Sign Language | README contains `ASL` or `sign language`. |
| technique | `computer-vision` | Computer Vision | README contains computer vision, OCR, pose estimation, image classification, object detection, or MNIST. |
| technique | `deterministic` | Deterministic | README or source contains deterministic, seeded, lockstep, reproducible, byte-for-byte, or "same seed". |
| technique | `godot` | Godot | `.gd`/`.tscn` file or `project.godot`. |
| technique | `javascript` | JavaScript | Any tracked `.js`/`.mjs`/`.cjs`/`.jsx`. |
| technique | `mcp` | MCP | README/manifest contains Model Context Protocol or MCP. |
| technique | `no_std` | no_std | README or a Rust source file contains `no_std`. |
| technique | `onnx` | ONNX | Tracked `.onnx` or README/manifest mentions ONNX. |
| technique | `pyodide` | Pyodide | README mentions Pyodide or pygbag. |
| technique | `python` | Python | Any tracked `.py`, `requirements.txt`, or `pyproject.toml`. |
| technique | `rag` | RAG | README contains RAG or retrieval-augmented. |
| technique | `rl` | Reinforcement Learning | README contains reinforcement learning, RL, policy, gymnasium, or stable-baselines. |
| technique | `rust` | Rust | `Cargo.toml` or any tracked `.rs`. |
| technique | `sqlite` | SQLite | `.db`/`.sqlite` file, or README/manifest mentions SQLite, sql.js, or better-sqlite3. |
| technique | `static` | Static / No-build | README says no build/static/zero-build/dependency-free, or a root `index.html` exists with no `package.json`. |
| technique | `tts` | Text-to-Speech | README contains TTS, text-to-speech, voice cloning, Kokoro, Chatterbox, or speech synthesis. |
| technique | `typescript` | TypeScript | Any tracked `.ts`/`.tsx` or `tsconfig.json`. |
| technique | `wasm` | WebAssembly | Tracked `.wasm`/`.wat`, or README/manifest mentions WebAssembly/WASM. |
| technique | `webgpu` | WebGPU | README/manifest mentions WebGPU. |
| technique | `webllm` | WebLLM | README/manifest mentions WebLLM. |

Rules are intentionally simple and testable. A tag may be present on a repo that
is not about that topic if the README mentions it; that is acceptable for a
presence tag. The final runtime may narrow a rule after a unit test shows
systematic noise, but it must not add a tag without a rule.

## Assignment policy

**Primary.** Exactly one value per repo, chosen from repository evidence. The
primary is the category a first-time browser should land in. It is not a claim
that the repo has no other dimension.

**Secondary.** At most two, and only where the cross-link is useful. Technology
overlap alone is not enough: a Python web app does not get `dev-tools` just
because it is code. Typical useful secondaries are genre + AI (`rl-livive-net`:
`games` + `ai-ml`), tool + infrastructure (`grail-livive-net`:
`dev-tools` + `infrastructure`), and language + web delivery (`yds-livive-net`
would qualify, though it is kept single in v0.2.0). The current corpus has 39
secondaries on 39 repos, a 43.8% multi-assignment rate.

**Uncategorized.** Three repos are deliberately in the bucket:

- `jpeckenpaugh` — profile README only.
- `app-livive-net` — manifesto README only; no implementation in the tree.
- `reflections` — narrative multi-agent record, not a software artifact.

These are visible in the client. A repo is not uncategorized merely because it
is small or a prototype.

**Provenance.** In v0.2.0 `repo_categories` is `manual`: a human read the repo
and wrote the assignment. Tags are `derived`: the backend applies the rules at
each anchor. Category assignments are current-only; no historical category
spans are fabricated. If a later version learns categories automatically, the
manual file remains the override source.

**Overrides.** Edit `cohorts/taxonomy.json` directly, keep the repo name exactly
as in `build/grail.db`, and move the old primary to secondary only if it still
helps navigation. Re-run `make review`; no wall-clock or generated field is
stored in the file. Do not edit `src/grail/taxonomy.py` to hard-code a repo
exception; overrides belong in the data file.

## Livive relationship

Livive's seven categories are a reasonable seed for Games, AI/ML, Dev Tools,
Language Tools, Education, and Web Apps. They are not the taxonomy:

- Livive covers 76 of the 89 repos and has no explicit uncategorized bucket.
- Livive gives each project one category, hiding cross-links such as RL games
  and language-data pipelines.
- Livive has no systems/infrastructure category, so WASM hypervisors,
  deterministic runtimes, and emulators are forced into Dev Tools or Education.
- Livive puts ASL provenance under Language Tools; our `vision-kinematics`
  category follows the actual content (video ingestion, pose, rigs).
- Livive can classify by product intent; we classify by repository evidence.

The four categories we did not carry over as top-level labels are split or
folded deliberately: Computer Vision → `vision-kinematics`; Language Tools →
`language-learning` plus `vision-kinematics` for ASL; Web Apps & Prototypes →
`web-apps`; Education & Teaching → `education`. Games, AI/ML, and Dev Tools
survive because the data supports them.
