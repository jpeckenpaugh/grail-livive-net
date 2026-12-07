# Taxonomy Evaluation (v0.2.0)

Scope: the 89 repos in `build/grail.db`, evaluated at the 2026-12-06 horizon.
Assignments are in `cohorts/taxonomy.json`; definitions and tag rules are in
`docs/TAXONOMY.md`.

## Rubric

| Criterion | What was checked | Result |
|---|---|---|
| Coverage | Every repo has a primary or an explicit uncategorized value. | 89/89 covered; 86 (96.6%) have a real primary, 3 uncategorized. |
| Category balance | Are categories non-empty and is one category swallowing the corpus? | All 8 non-empty. Largest primary is Games at 25 (28.1%); smallest are Language and Infrastructure at 5 each (5.6%). |
| Multi-assignment | How many repos have a useful second browsing path? | 39/89 (43.8%), one secondary each; no repo has two. |
| Human interpretability | Can a new reader predict where a repo lives from the label? | Eight flat labels, no nested taxonomy, no invented compound labels. Ambiguous cases are called out below. |
| Cross-link usefulness | Do secondaries expose non-obvious relationships? | AI/ML reaches 35 repos after secondaries; Games 31; Dev Tools 15; Infrastructure 9. Cross-links include RL games, P2P infrastructure, and AI-assisted dev tools. |
| Stability | Are slugs and rules deterministic and source-controlled? | Lowercase slugs; categories manual in one JSON; tags rule-based with no wall-clock fields. Two extra local clones (`sd-langtutor.github.io`, `tiny-rs-livive-net`) are outside the 89-repo DB and were not assigned. |

Category counts (primary / unique including secondaries):

| Category | Primary | Unique incl. secondary |
|---|---:|---:|
| `games` | 25 | 31 |
| `ai-ml` | 15 | 35 |
| `web-apps` | 11 | 13 |
| `dev-tools` | 10 | 15 |
| `education` | 8 | 10 |
| `vision-kinematics` | 7 | 7 |
| `language-learning` | 5 | 5 |
| `infrastructure` | 5 | 9 |
| `uncategorized` | 3 | 3 |

The union column does not sum to 89 because 39 repos appear in two categories.
AI/ML is deliberately the widest cross-cut: many games, tools, and education
projects use models or evaluate them without being AI-first.

## 20-repo sample

Ordered by first commit date: rows 1–5 are early (Jan–May 2026), 6–11 middle
(Aug–Sep), 12–20 recent (Oct–Dec). The sample is purposive, not random.

| Repo | Primary | Secondary | Representative tags | Rationale |
|---|---|---|---|---|
| `ai_chat_distil_01` | `ai-ml` | — | `python`, `tts`, `model` | Closed-set speech reconstruction POC; the artifact is a lightweight speech model. |
| `nexttext` | `dev-tools` | `ai-ml` | `python`, `library`, `deterministic`, `pyodide` | Deterministic text-debiasing toolkit used to test AI pipelines; library, not a tutor. |
| `lokarta` | `games` | — | `python`, `pyodide`, `deterministic`, `browser` | Terminal RPG with a Pyodide browser build; game first, runtime second. |
| `EuchreGame` | `games` | `ai-ml` | `python`, `pyodide`, `rl`, `wasm` | Card game plus synthetic-data/RL factory; the AI work supports the game. |
| `lumentera` | `games` | — | `rust`, `wasm`, `browser`, `demo` | Platformer with a Rust/WASM browser port; no separate platform category needed. |
| `docker-sql-lessons` | `education` | `dev-tools` | `python`, `sqlite`, `server`, `cli` | Two Docker lessons; secondary Dev Tools because the lessons teach tooling. |
| `p2p-ttt` | `games` | `infrastructure` | `javascript`, `sqlite`, `wasm`, `browser` | WebRTC game; secondary Infrastructure for P2P signalling, OPFS, and SQLite/WASM. |
| `c3pa-explorer` | `web-apps` | — | `python`, `sqlite`, `wasm`, `dataset` | Dual FastAPI/browser SQLite app for exploring a dataset; product-shaped, not a reusable parser. |
| `mines-sm` | `ai-ml` | `games` | `rust`, `no_std`, `rl`, `wasm`, `deterministic` | no_std Minesweeper environment for RL; secondary Games because the environment is a game. |
| `snow-cuad` | `web-apps` | — | `python`, `dataset`, `server`, `tool` | Lawyer-facing contract search app over CUAD/Snowflake; the UI is the product. |
| `rl-livive-net` | `ai-ml` | `games` | `python`, `rl`, `onnx`, `pyodide` | RL policy lab; secondary Games because the demo is a playable LunarLander cabinet. |
| `chk-livive-net` | `games` | `ai-ml` | `javascript`, `webgpu`, `webllm`, `godot` | Checkers with Minimax, WebLLM personas, and a Godot 3D edition; AI is in service of play. |
| `ocr-livive-net` | `vision-kinematics` | `ai-ml` | `rust`, `wasm`, `computer-vision`, `demo` | Browser OCR/classifier lab; secondary AI/ML for the hand-written classifiers. |
| `ckpe-livive-net` | `vision-kinematics` | `ai-ml` | `asl`, `computer-vision`, `browser`, `static` | ASL pose inspector; secondary AI/ML for the constrained kinematic estimator. |
| `kor-livive-net` | `language-learning` | — | `javascript`, `static`, `demo` | Korean vocabulary tutor; learner-facing language app, not a model project. |
| `theseus-livive-net` | `infrastructure` | `ai-ml` | `rust`, `no_std`, `rl`, `deterministic` | Deterministic maze state machine with an RL action surface; the simulation is the artifact. |
| `wasm-livive-net` | `education` | `infrastructure` | `wasm`, `static`, `article` | Editorial explainer about WebAssembly; secondary Infrastructure because the subject is runtime architecture. |
| `tool-ops-livive-net` | `dev-tools` | `ai-ml` | `python`, `sqlite`, `mcp`, `server`, `tool` | MCP/CLI tool registry with evaluation and promotion gates; secondary AI/ML for agent tools. |
| `grail-livive-net` | `dev-tools` | `infrastructure` | `python`, `sqlite`, `cli`, `deterministic` | Repository anchor index; secondary Infrastructure for the crawler and SQLite store. |
| `app-livive-net` | `uncategorized` | — | — | README-only manifesto, no code in the tree; visible in the bucket rather than guessed into a category. |

## Comparison with livive categories

Livive's `projects.json` has seven categories over 73 catalogue entries (77
repos after expanding grouped entries). It covers 76 of our 89 repos; 13 are
absent, including `grail-livive-net`, `umpire-livive-net`, `llw-livive-net`,
`lodolite-livive-net`, `cp-livive-net`, `cm-livive-net`, `app-livive-net`, and
`reflections`.

What livive does well: its largest buckets — Games (21), AI/ML Experiments (12),
Dev Tools (11), Web Apps & Prototypes (10), Language Tools (9) — match the
portfolio's real centre of mass. Games, AI/ML, and Dev Tools were kept as
top-level labels because the evidence supported them. Its technique tags
(`webgpu`, `webllm`, `godot`, `pyodide`, `rl`, `wasm`) were useful candidate
signals and several became stable tags here.

What it misses: there is no systems/infrastructure category, so deterministic
runtimes, WASM hypervisors, emulators, and hardware simulations are forced into
Dev Tools or Education. There is no uncategorized bucket, so every catalogued
project must look classifiable. And the catalogue is project-shaped: it can use
marketing intent, while this taxonomy must be defensible from repository
evidence.

Where it forces a single box (representative overrides):

| Repo | Livive category | GRAIL primary | Why |
|---|---|---|---|
| `rl-livive-net` | Games | `ai-ml` (`games` secondary) | The repo is an RL policy lab and ONNX export pipeline; the game is the demo shell. |
| `fast-ttt` | Education | `games` (`dev-tools` secondary) | It is a playable HTTP Tic-Tac-Toe server, not a lesson. |
| `robot-motion-studio` | Web Apps & Prototypes | `vision-kinematics` (`web-apps` secondary) | Servo kinematics and motion sequencing dominate the product. |
| `oblique-livive-net` | Web Apps & Prototypes | `dev-tools` (`games` secondary) | It is a game-world/sprite sandbox, not an end-user web app. |
| `theseus-livive-net` | Education & Teaching | `infrastructure` (`ai-ml` secondary) | The artifact is a deterministic `no_std` state machine and RL surface. |
| `chtbx-livive-net` | Language Tools | `ai-ml` | It is a zero-shot voice-cloning/TTS experiment, not a language tutor. |
| `wasm-fb-livive-net` | Dev Tools | `infrastructure` (`dev-tools` secondary) | The subject is the host/guest hypervisor and framebuffer boundary. |
| `lexd-livive-net`, `lexd-sl-src` | Language Tools | `vision-kinematics` (`ai-ml` secondary) | The content is ASL video ingestion, coordinates, keyframes, and tensors. |
| `snow-cuad`, `snow-compliance-demo` | Dev Tools | `web-apps` (`dev-tools` secondary for compliance) | Both are lawyer/board-facing applications over SQL data. |
| `tech-livive-net` | Web Apps & Prototypes | `education` (`dev-tools` secondary) | It is a static technical publication, not an application. |
| `c3pa-sentence-label-parser` | Language Tools | `dev-tools` (`ai-ml` secondary) | It is a dataset parser used by ML work, not a learner-facing language tool. |
| `seekdepth.org` | AI/ML Experiments | `education` (`ai-ml` secondary) | It is a long-form essay site; there is no model or training code. |

The pattern: livive classifies by what the project is presented as; GRAIL
classifies by what the repository contains.

## Computed findings

- **Primary assignments:** 86 real + 3 uncategorized.
- **Multi-category repos:** 39 (43.8%). All are two-category; there are 39
  secondary edges, no three-category repos.
- **Uncategorized:** 3 — `jpeckenpaugh`, `app-livive-net`, `reflections`.
- **Largest cross-links:** AI/ML 35 unique repos, Games 31, Dev Tools 15, Web
  Apps 13, Education 10, Infrastructure 9.
- **Tag frequency (top 20 by count, rule-preview scan of 89 HEAD
  trees/READMEs; 21 tags shown because of a tie at rank 20):**

| Tag | Count | Tag | Count |
|---|---:|---|---:|
| `browser` | 65 | `sqlite` | 26 |
| `javascript` | 63 | `article` | 23 |
| `python` | 52 | `tool` | 22 |
| `demo` | 50 | `library` | 21 |
| `static` | 47 | `typescript` | 15 |
| `deterministic` | 46 | `edge` | 14 |
| `wasm` | 32 | `rust` | 13 |
| `server` | 31 | `tts` | 11 |
| `dataset` | 30 | `no_std` | 11 |
| `cli` | 26 | `onnx` | 11 |
| `model` | 26 | | |

The long tail is
`rl` (9), `webgpu` (7), `computer-vision` (7), `webllm` (6), `pyodide` (5),
`rag` (4), `asl` (4), `godot` (3), `mcp` (2).

These counts are from a deterministic preview of the rules in
`docs/TAXONOMY.md`, not from the final span builder. They confirm what the
corpus is: browser-heavy, JavaScript/Python-heavy, demo-heavy, and
deterministic-system-heavy. They also show the expected false-positive risk:
README prose can mention a technology that is not central to the repo.

## Limitations

- **Categories are editorial and current.** There are no historical category
  spans in v0.2.0. A repo that changed identity keeps one current primary.
- **Tags are content-derived, not semantic.** A README that links to another
  project can tag the linker. Mentions are scoped to README/manifests/root HTML,
  but noise remains.
- **No GitHub topics or language API.** Classification used only the local bare
  clones: tree, README, manifests, and file types.
- **Sample is purposive.** It covers early, middle, and recent repos and all
  eight categories, but it is not a random sample and does not support
  statistical claims.
- **Two local clones are outside scope.** `sd-langtutor.github.io` and
  `tiny-rs-livive-net` exist in `build/cache` but not in `build/grail.db`; they
  are not assigned and do not affect the counts.
- **Livive comparison is incomplete by construction.** 13 repos have no
  portfolio entry, so there is no livive category to compare for them.
- **Tag counts will move.** The numbers above are a rule preview; the backend's
  anchor-by-anchor scan will produce different totals when rules are narrowed or
  when early trees lack a file that the HEAD tree has.
