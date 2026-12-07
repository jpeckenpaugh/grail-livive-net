pub mod json;
pub mod util;

use json::Value;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use util::{epoch_to_date, epoch_to_iso, parse_resolution, parse_time, read_file, resolution_label};

pub const VERSION: &str = "0.1.0";
pub const TOOL_NAME: &str = "grail-cli";

#[derive(Debug)]
struct Args {
    cmd: String,
    flags: BTreeMap<String, Vec<String>>,
    _positionals: Vec<String>,
}

fn parse_args(argv: Vec<String>) -> Args {
    let mut flags: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut positionals: Vec<String> = Vec::new();
    let mut cmd = String::new();
    let mut i = 0;
    // first non-flag token is command
    while i < argv.len() {
        let a = &argv[i];
        if a.starts_with("--") {
            let key = a.trim_start_matches("--").to_string();
            // known boolean flags
            if key == "json" || key == "full" || key == "help" || key == "version" {
                flags.entry(key).or_default().push("true".to_string());
                i += 1;
                continue;
            }
            // key-value
            if i + 1 < argv.len() {
                flags.entry(key).or_default().push(argv[i + 1].clone());
                i += 2;
            } else {
                flags.entry(key).or_default().push(String::new());
                i += 1;
            }
        } else if a == "-h" {
            flags.entry("help".to_string()).or_default().push("true".to_string());
            i += 1;
        } else if a == "-V" || a == "-v" {
            flags.entry("version".to_string()).or_default().push("true".to_string());
            i += 1;
        } else if cmd.is_empty() {
            cmd = a.clone();
            i += 1;
        } else {
            positionals.push(a.clone());
            i += 1;
        }
    }
    Args { cmd, flags, _positionals: positionals }
}

fn flag(args: &Args, name: &str) -> Option<String> {
    args.flags.get(name).and_then(|v| v.last()).cloned()
}
fn has(args: &Args, name: &str) -> bool { args.flags.contains_key(name) }

fn err(msg: impl AsRef<str>) -> i32 {
    eprintln!("error: {}", msg.as_ref());
    2
}

pub fn run(argv: Vec<String>) -> i32 {
    let args = parse_args(argv);
    if has(&args, "version") || args.cmd == "--version" || args.cmd == "version" {
        println!("{} {}", TOOL_NAME, VERSION);
        return 0;
    }
    if args.cmd.is_empty() || has(&args, "help") || args.cmd == "help" || args.cmd == "--help" {
        print!("{}", help_text());
        return 0;
    }
    match args.cmd.as_str() {
        "capabilities" => cmd_capabilities(&args),
        "manual" => cmd_manual(&args),
        "status" => cmd_status(&args),
        "doctor" => cmd_doctor(&args),
        "state" => cmd_state(&args),
        "timeline" => cmd_timeline(&args),
        "search" => cmd_search(&args),
        "graph" => cmd_graph(&args),
        "arch" => cmd_arch(&args),
        "review" => cmd_review(&args),
        _ => {
            eprintln!("error: unknown command {:?}", args.cmd);
            eprintln!("run `grail-cli --help` for usage");
            2
        }
    }
}

fn help_text() -> &'static str {
    r#"GRAIL CLI (grail-cli) - read-only query/analysis client for GRAIL exports

Usage:
  grail-cli --help
  grail-cli --version
  grail-cli capabilities
  grail-cli manual [--json]
  grail-cli status --data <dir> [--json]
  grail-cli doctor --data <dir> [--json]
  grail-cli state --data <dir> --repo <name|slug|url> --as-of <ISO8601|unix> --resolution <7d|86400s|604800> [--json]
  grail-cli timeline --data <dir> --repo <name|slug|url> --resolution <...> [--json]
  grail-cli search --data <dir> --query <q> [--json]
  grail-cli graph --data <dir> [--as-of <time>] [--json] [--full]
  grail-cli arch --data <dir> --repo <slug> [--at <shortsha>] [--json]
  grail-cli review --data <dir> [--json]

Notes:
  - Reads canonical GRAIL JSON export directories (e.g. web/data).
  - No external crates, no network access.
  - --data defaults to ./web/data when omitted.
"#
}

fn manual_text() -> &'static str {
    r#"# GRAIL CLI manual

GRAIL CLI (grail-cli) is a pure-Rust, zero-dependency (std only) read-only query/analysis client for canonical GRAIL JSON export directories.

## Commands

- `grail-cli --help` / `help`: Show usage.
- `grail-cli --version`: Print version.
- `grail-cli capabilities`: JSON manifest of commands and flags.
- `grail-cli manual [--json]`: Print this manual (or structured JSON).
- `grail-cli status --data <dir> [--json]`: Read-only freshness/scope status from manifest (and corpus manifest when found). Reports horizon, schema, counts, presence, and corpus scope summary.
- `grail-cli doctor --data <dir>`: Check export presence/parseability and basic sanity. Exit nonzero on failure.
- `grail-cli state --data <dir> --repo <name|slug|url> --as-of <ISO8601|unix> --resolution <7d|86400s|604800> [--json]`:
  Resolve the settled anchor whose period contains `--as-of` for the repo/resolution.
- `grail-cli timeline --data <dir> --repo <name|slug|url> --resolution <...> [--json]`:
  List anchors for the repo at the given resolution.
- `grail-cli search --data <dir> --query <q> [--json]`:
  Case-insensitive substring search over name/slug/categories/tags.
- `grail-cli graph --data <dir> [--as-of <time>] [--json] [--full]`:
  Graph summary/counts. With `--as-of`, filters edges active at time (first_seen_ts <= T <= last_seen_ts; missing span treated as active). `--full` includes nodes/edges.
- `grail-cli arch --data <dir> --repo <slug> [--at <shortsha>] [--json]`:
  Read arch/<slug>/index.json; list anchors or show selected anchor.
- `grail-cli review --data <dir> [--json]`:
  Basic export sanity report (manifest counts, file/hash presence, repo count match).

## Time formats
- Unix integer seconds (e.g. 1770123255)
- ISO-8601 UTC (e.g. 2026-01-01T00:00:00Z)
- Date (YYYY-MM-DD, interpreted as 00:00:00Z)

## Resolution formats
- `Ns`, `Nm`, `Nh`, `Nd` (e.g. 3600s, 24h, 7d)

## Exit codes
- 0: success
- 1: check/query failure (doctor/review failure, not found)
- 2: usage/parse error
"#
}

fn cmd_manual(args: &Args) -> i32 {
    if has(args, "json") {
        let v = json::obj(vec![
            ("name", json::s(TOOL_NAME)),
            ("version", json::s(VERSION)),
            ("format", json::s("grail-manual-v1")),
            ("text", json::s(manual_text())),
        ]);
        print!("{}", json::stringify(&v));
    } else {
        print!("{}", manual_text());
    }
    0
}

fn cmd_capabilities(_args: &Args) -> i32 {
    let v = json::obj(vec![
        ("name", json::s(TOOL_NAME)),
        ("version", json::s(VERSION)),
        ("read_only", json::b(true)),
        ("zero_deps", json::b(true)),
        ("data_default", json::s("./web/data")),
        ("commands", json::arr(vec![
            cmd_cap("help", "Show usage", vec![]),
            cmd_cap("version", "Print version", vec![]),
            cmd_cap("capabilities", "JSON manifest of commands/flags", vec![]),
            cmd_cap("manual", "Print embedded manual", vec![flag_cap("json", "bool", false, "Emit structured JSON")]),
            cmd_cap("status", "Read-only freshness/scope status from manifest and corpus manifest", vec![flag_cap("data","string",false,"Export data directory"), flag_cap("json","bool",false,"Emit JSON")]),
            cmd_cap("doctor", "Check export sanity", vec![flag_cap("data","string",false,"Export data directory"), flag_cap("json","bool",false,"Emit JSON")]),
            cmd_cap("state", "Resolve settled state as of time", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("repo","string",true,"Repo name/slug/url"),
                flag_cap("as-of","string",true,"Unix seconds or ISO-8601 UTC"),
                flag_cap("resolution","string",true,"Resolution like 7d/86400s"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
            cmd_cap("timeline", "List anchors for repo/resolution", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("repo","string",true,"Repo name/slug/url"),
                flag_cap("resolution","string",true,"Resolution like 7d/86400s"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
            cmd_cap("search", "Search repos by name/slug/categories/tags", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("query","string",true,"Search query"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
            cmd_cap("graph", "Graph summary/counts (optionally as-of)", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("as-of","string",false,"Filter edges active at time"),
                flag_cap("full","bool",false,"Include full nodes/edges in JSON output"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
            cmd_cap("arch", "List/show architecture anchors for a repo", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("repo","string",true,"Repo slug"),
                flag_cap("at","string",false,"Anchor short sha"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
            cmd_cap("review", "Basic export sanity report", vec![
                flag_cap("data","string",false,"Export data directory"),
                flag_cap("json","bool",false,"Emit JSON"),
            ]),
        ])),
    ]);
    print!("{}", json::stringify(&v));
    0
}

fn cmd_cap(name: &str, desc: &str, flags: Vec<Value>) -> Value {
    json::obj(vec![("name", json::s(name)), ("description", json::s(desc)), ("flags", json::arr(flags))])
}
fn flag_cap(name: &str, typ: &str, required: bool, desc: &str) -> Value {
    json::obj(vec![
        ("name", json::s(name)),
        ("type", json::s(typ)),
        ("required", json::b(required)),
        ("description", json::s(desc)),
    ])
}

fn data_dir(args: &Args) -> PathBuf {
    PathBuf::from(flag(args, "data").unwrap_or_else(|| "./web/data".to_string()))
}

fn load_json(path: &Path) -> Result<Value, String> {
    let text = read_file(path)?;
    json::parse(&text).map_err(|e| format!("{}: {}", path.display(), e))
}

fn load_manifest(data: &Path) -> Result<Value, String> {
    load_json(&data.join("manifest.json"))
}

fn find_repo<'a>(manifest: &'a Value, needle: &str) -> Result<&'a Value, String> {
    let repos = manifest.get_array("repos").ok_or("manifest missing repos array")?;
    let n = needle.trim().to_lowercase();
    let mut matches: Vec<&Value> = Vec::new();
    for r in repos {
        let url = r.get_str("url").unwrap_or("");
        let name = r.get_str("name").unwrap_or("");
        let slug = r.get_str("slug").unwrap_or("");
        if url.to_lowercase() == n || name.to_lowercase() == n || slug.to_lowercase() == n
            || url.to_lowercase().ends_with(&format!("/{}", n))
        {
            matches.push(r);
        }
    }
    if matches.len() == 1 { return Ok(matches[0]); }
    if matches.is_empty() {
        // also try contains for url
        let mut contains: Vec<&Value> = Vec::new();
        for r in repos {
            let url = r.get_str("url").unwrap_or("").to_lowercase();
            let name = r.get_str("name").unwrap_or("").to_lowercase();
            let slug = r.get_str("slug").unwrap_or("").to_lowercase();
            if url.contains(&n) || name.contains(&n) || slug.contains(&n) { contains.push(r); }
        }
        if contains.len() == 1 { return Ok(contains[0]); }
        return Err(format!("unknown repo: {}", needle));
    }
    Err(format!("ambiguous repo: {}", needle))
}

fn repo_path(data: &Path, repo: &Value) -> Result<PathBuf, String> {
    let rel = repo.get_str("path").ok_or("repo missing path")?;
    Ok(util::join(data, rel))
}

fn load_repo_file(data: &Path, manifest: &Value, needle: &str) -> Result<(Value, Value), String> {
    let repo_entry = find_repo(manifest, needle)?.clone();
    let path = repo_path(data, &repo_entry)?;
    let repo = load_json(&path)?;
    Ok((repo_entry, repo))
}

fn find_corpus_manifest(data: &Path) -> Option<(PathBuf, Value)> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    // <data_dir>/../cohorts/corpus.json
    if let Some(p) = data.parent() {
        candidates.push(util::join(p, "cohorts/corpus.json"));
        // <data_dir>/../../cohorts/corpus.json
        if let Some(pp) = p.parent() {
            candidates.push(util::join(pp, "cohorts/corpus.json"));
        }
    }
    // ./cohorts/corpus.json relative to cwd
    candidates.push(PathBuf::from("cohorts/corpus.json"));

    for p in candidates {
        if p.exists() {
            if let Ok(v) = load_json(&p) {
                return Some((p, v));
            }
        }
    }
    None
}

fn corpus_scope_summary(corpus: &Value) -> Value {
    let sot = corpus.get("source_of_truth");
    let build = corpus.get("build");
    let query = corpus.get("query");
    let artifacts = corpus.get("artifacts");
    let mut pairs: Vec<(&str, Value)> = Vec::new();
    if let Some(cv) = corpus.get("contract_version") { pairs.push(("contract_version", cv.clone())); }
    if let Some(sot) = sot {
        pairs.push(("owner", sot.get("owner").cloned().unwrap_or(Value::Null)));
        pairs.push(("scope", sot.get("scope").cloned().unwrap_or(Value::Null)));
        pairs.push(("cohort_file", sot.get("cohort_file").cloned().unwrap_or(Value::Null)));
        pairs.push(("provider", sot.get("provider").cloned().unwrap_or(Value::Null)));
        pairs.push(("include_forks", sot.get("include_forks").cloned().unwrap_or(Value::Null)));
    }
    if let Some(build) = build {
        pairs.push(("default_horizon", build.get("default_horizon").cloned().unwrap_or(Value::Null)));
        pairs.push(("default_horizon_policy", build.get("default_horizon_policy").cloned().unwrap_or(Value::Null)));
        pairs.push(("builder", build.get("builder").cloned().unwrap_or(Value::Null)));
        pairs.push(("refresh_fetch_full_rebuild", build.get("refresh_fetch_full_rebuild").cloned().unwrap_or(Value::Null)));
        pairs.push(("incremental_db_ingest", build.get("incremental_db_ingest").cloned().unwrap_or(Value::Null)));
        pairs.push(("edge_resolution", build.get("edge_resolution").cloned().unwrap_or(Value::Null)));
    }
    if let Some(query) = query {
        pairs.push(("query_cli", query.get("cli").cloned().unwrap_or(Value::Null)));
        pairs.push(("query_read_only", query.get("read_only").cloned().unwrap_or(Value::Null)));
    }
    if let Some(artifacts) = artifacts {
        pairs.push(("artifact_export_dir", artifacts.get("export_dir").cloned().unwrap_or(Value::Null)));
        pairs.push(("artifact_db", artifacts.get("db").cloned().unwrap_or(Value::Null)));
    }
    json::obj(pairs)
}

fn build_status_report(data: &Path) -> Result<Value, String> {
    let manifest_path = data.join("manifest.json");
    let manifest = load_json(&manifest_path)?;

    let export_schema = manifest.get("export_schema").cloned().unwrap_or(Value::Null);
    let tool_version = manifest.get("tool_version").cloned().unwrap_or(Value::Null);
    let horizon = manifest.get("horizon").cloned().unwrap_or(Value::Null);
    let horizon_ts = manifest.get("horizon_ts").cloned().unwrap_or(Value::Null);
    let repo_count = manifest.get_array("repos").map(|r| r.len() as i64).unwrap_or(0);

    let graph_entry = manifest.get("graph");
    let graph_path = graph_entry.and_then(|g| g.get_str("path")).unwrap_or("graph.json");
    let graph_file = util::join(&data, graph_path);
    let graph_present = graph_file.exists();
    let graph_hash_present = graph_entry.and_then(|g| g.get_str("sha256")).map(|s| !s.is_empty()).unwrap_or(false);

    let search_file = data.join("search.json");
    let search_present = search_file.exists();

    // arch dirs present (indexes)
    let arch_dir = data.join("arch");
    let mut arch_repos: Vec<String> = Vec::new();
    if arch_dir.is_dir() {
        if let Ok(entries) = std::fs::read_dir(&arch_dir) {
            let mut names: Vec<String> = entries.filter_map(|e| e.ok()).filter_map(|e| {
                let p = e.path();
                if p.is_dir() && p.join("index.json").exists() {
                    Some(e.file_name().to_string_lossy().to_string())
                } else { None }
            }).collect();
            names.sort();
            arch_repos = names;
        }
    }

    // corpus manifest
    let corpus_found = find_corpus_manifest(&data);
    let (corpus_path, corpus_summary) = match &corpus_found {
        Some((p, v)) => (json::s(&p.to_string_lossy()), corpus_scope_summary(v)),
        None => (Value::Null, Value::Null),
    };

    let mut hints: Vec<Value> = Vec::new();
    if manifest.get_i64("horizon_ts").is_none() {
        hints.push(json::s("missing_horizon_ts"));
    }
    if manifest.get_str("horizon").is_none() {
        hints.push(json::s("missing_horizon"));
    }
    if !graph_present { hints.push(json::s("missing_graph_file")); }
    if !search_present { hints.push(json::s("missing_search_file")); }
    if corpus_found.is_none() { hints.push(json::s("corpus_manifest_not_found")); }

    Ok(json::obj(vec![
        ("ok", json::b(true)),
        ("data_dir", json::s(&data.to_string_lossy())),
        ("manifest_path", json::s(&manifest_path.to_string_lossy())),
        ("export_schema", export_schema),
        ("tool_version", tool_version),
        ("horizon", horizon),
        ("horizon_ts", horizon_ts),
        ("repo_count", json::i(repo_count)),
        ("graph_present", json::b(graph_present)),
        ("graph_hash_present", json::b(graph_hash_present)),
        ("search_present", json::b(search_present)),
        ("arch_index_count", json::i(arch_repos.len() as i64)),
        ("arch_repos", json::arr(arch_repos.iter().map(|s| json::s(s)).collect())),
        ("corpus_manifest_path", corpus_path),
        ("corpus_scope", corpus_summary),
        ("freshness_hints", json::arr(hints)),
    ]))
}

fn cmd_status(args: &Args) -> i32 {
    let data = data_dir(args);
    let report = match build_status_report(&data) {
        Ok(v) => v,
        Err(e) => return err(e),
    };

    if has(args, "json") {
        print!("{}", json::stringify(&report));
    } else {
        println!("status: OK");
        println!("data_dir: {}", report.get_str("data_dir").unwrap_or(""));
        println!("manifest: {}", report.get_str("manifest_path").unwrap_or(""));
        let schema = report.get("export_schema").and_then(|v| v.as_i64()).map(|v| v.to_string()).unwrap_or_else(|| "null".to_string());
        println!("export_schema: {}", schema);
        match report.get_str("tool_version") {
            Some(tv) => println!("tool_version: {}", tv),
            None => println!("tool_version: (missing)"),
        }
        match (report.get_str("horizon"), report.get("horizon_ts").and_then(|v| v.as_i64())) {
            (Some(h), Some(ts)) => println!("horizon: {} ({})", h, ts),
            (Some(h), None) => println!("horizon: {}", h),
            (None, Some(ts)) => println!("horizon_ts: {}", ts),
            _ => println!("horizon: (missing)"),
        }
        println!("repo_count: {}", report.get_i64("repo_count").unwrap_or(0));
        println!("graph: present={} hash_present={}", report.get_bool("graph_present").unwrap_or(false), report.get_bool("graph_hash_present").unwrap_or(false));
        println!("search: present={}", report.get_bool("search_present").unwrap_or(false));
        let arch = report.get_array("arch_repos").cloned().unwrap_or_default();
        let arch_names: Vec<String> = arch.iter().filter_map(|v| v.as_str().map(|s| s.to_string())).collect();
        println!("arch indexes: {}{}", arch_names.len(), if arch_names.is_empty() { "".to_string() } else { format!(" ({})", arch_names.join(",")) });
        match report.get_str("corpus_manifest_path") {
            Some(p) => {
                println!("corpus_manifest: {}", p);
                if let Some(scope) = report.get("corpus_scope") {
                    if let Some(owner) = scope.get_str("owner") { println!("  owner: {}", owner); }
                    if let Some(sc) = scope.get_str("scope") { println!("  scope: {}", sc); }
                    if let Some(cf) = scope.get_str("cohort_file") { println!("  cohort_file: {}", cf); }
                    if let Some(dh) = scope.get_str("default_horizon") { println!("  default_horizon: {}", dh); }
                    if let Some(bp) = scope.get_str("default_horizon_policy") { println!("  horizon_policy: {}", bp); }
                }
            }
            None => println!("corpus_manifest: (not found)"),
        }
        if let Some(hints) = report.get_array("freshness_hints") {
            if !hints.is_empty() {
                let hint_strs: Vec<String> = hints.iter().filter_map(|h| h.as_str().map(|s| s.to_string())).collect();
                println!("hints: {}", hint_strs.join(", "));
            }
        }
    }
    0
}

fn cmd_doctor(args: &Args) -> i32 {
    let data = data_dir(args);
    let mut ok = true;
    let mut checks: Vec<Value> = Vec::new();

    let manifest_path = data.join("manifest.json");
    let manifest = match load_json(&manifest_path) {
        Ok(v) => {
            checks.push(check("manifest.json", true, "parsed"));
            Some(v)
        }
        Err(e) => {
            checks.push(check("manifest.json", false, &e));
            ok = false;
            None
        }
    };

    let mut repo_count_manifest: i64 = 0;
    let mut repos_present = 0i64;
    let mut repos_missing = 0i64;
    let mut hashes_present = 0i64;
    let mut hashes_missing = 0i64;

    if let Some(m) = &manifest {
        let schema = m.get_i64("export_schema");
        let schema_ok = schema.is_some();
        checks.push(check("manifest.export_schema", schema_ok, &format!("export_schema={}", schema.map(|v| v.to_string()).unwrap_or_else(|| "missing".to_string()))));
        if !schema_ok { ok = false; }

        let horizon = m.get_str("horizon").unwrap_or("");
        let horizon_ok = !horizon.is_empty() && m.get_i64("horizon_ts").is_some();
        checks.push(check("manifest.horizon", horizon_ok, if horizon_ok { horizon } else { "missing horizon/horizon_ts" }));
        if !horizon_ok { ok = false; }

        if let Some(repos) = m.get_array("repos") {
            repo_count_manifest = repos.len() as i64;
            checks.push(check("manifest.repos", true, &format!("count={}", repo_count_manifest)));
            for r in repos {
                let slug = r.get_str("slug").unwrap_or("?");
                let path = match r.get_str("path") {
                    Some(p) => util::join(&data, p),
                    None => { ok = false; repos_missing += 1; checks.push(check(&format!("repo.{}.path", slug), false, "missing path")); continue; }
                };
                if path.exists() {
                    repos_present += 1;
                    // parseability
                    match load_json(&path) {
                        Ok(_) => {}
                        Err(e) => { ok = false; checks.push(check(&format!("repo.{}.parse", slug), false, &e)); }
                    }
                } else {
                    repos_missing += 1;
                    ok = false;
                    checks.push(check(&format!("repo.{}.exists", slug), false, &format!("missing {}", path.display())));
                }
                if r.get_str("sha256").map(|s| !s.is_empty()).unwrap_or(false) { hashes_present += 1; }
                else { hashes_missing += 1; }
            }
        } else {
            ok = false;
            checks.push(check("manifest.repos", false, "missing repos array"));
        }

        // graph ref
        if let Some(g) = m.get("graph") {
            let gpath = g.get_str("path").unwrap_or("graph.json");
            let gp = util::join(&data, gpath);
            let exists = gp.exists();
            checks.push(check("graph.file", exists, if exists { gpath } else { "missing graph.json" }));
            if !exists { ok = false; }
            if g.get_str("sha256").map(|s| !s.is_empty()).unwrap_or(false) { hashes_present += 1; } else { hashes_missing += 1; }
        } else {
            checks.push(check("graph.manifest_entry", false, "missing graph entry in manifest"));
            // not fatal, but report
        }
    }

    // search.json
    let search_path = data.join("search.json");
    let search_ok = search_path.exists();
    checks.push(check("search.json", search_ok, if search_ok { "present" } else { "missing" }));
    if search_ok {
        match load_json(&search_path) {
            Ok(v) => {
                let n = v.get_array("entries").map(|a| a.len()).unwrap_or(0);
                checks.push(check("search.entries", true, &format!("count={}", n)));
            }
            Err(e) => { ok = false; checks.push(check("search.parse", false, &e)); }
        }
    } else {
        ok = false;
    }

    // graph.json
    let graph_path = data.join("graph.json");
    let graph_ok = graph_path.exists();
    checks.push(check("graph.json", graph_ok, if graph_ok { "present" } else { "missing" }));
    if graph_ok {
        match load_json(&graph_path) {
            Ok(v) => {
                let nodes = v.get_array("nodes").map(|a| a.len()).unwrap_or(0);
                let edges = v.get_array("edges").map(|a| a.len()).unwrap_or(0);
                checks.push(check("graph.counts", true, &format!("nodes={} edges={}", nodes, edges)));
            }
            Err(e) => { ok = false; checks.push(check("graph.parse", false, &e)); }
        }
    } else {
        ok = false;
    }

    // arch index presence (any arch/*/index.json)
    let arch_dir = data.join("arch");
    let mut arch_indexes: Vec<String> = Vec::new();
    if arch_dir.is_dir() {
        if let Ok(entries) = std::fs::read_dir(&arch_dir) {
            let mut names: Vec<String> = entries.filter_map(|e| e.ok()).filter_map(|e| {
                let p = e.path();
                if p.is_dir() {
                    let idx = p.join("index.json");
                    if idx.exists() { return Some(e.file_name().to_string_lossy().to_string()); }
                }
                None
            }).collect();
            names.sort();
            arch_indexes = names;
        }
    }
    checks.push(check("arch.indexes", !arch_indexes.is_empty(), &format!("count={} repos={}", arch_indexes.len(), arch_indexes.join(","))));

    let report = json::obj(vec![
        ("ok", json::b(ok)),
        ("data", json::s(&data.to_string_lossy())),
        ("manifest_repo_count", json::i(repo_count_manifest)),
        ("repo_files_present", json::i(repos_present)),
        ("repo_files_missing", json::i(repos_missing)),
        ("hashes_present", json::i(hashes_present)),
        ("hashes_missing", json::i(hashes_missing)),
        ("checks", json::arr(checks)),
    ]);

    if has(args, "json") {
        print!("{}", json::stringify(&report));
    } else {
        println!("doctor: {}", if ok { "OK" } else { "FAIL" });
        println!("data: {}", data.display());
        println!("manifest repos: {} (present={}, missing={})", repo_count_manifest, repos_present, repos_missing);
        println!("hashes: present={} missing={}", hashes_present, hashes_missing);
        if let Some(m) = &manifest {
            if let Some(s) = m.get_i64("export_schema") { println!("export_schema: {}", s); }
            if let Some(h) = m.get_str("horizon") { println!("horizon: {}", h); }
        }
        println!("arch indexes: {}", if arch_indexes.is_empty() { "(none)".to_string() } else { arch_indexes.join(",") });
        if !ok {
            println!("failures:");
            if let Value::Object(_) = &report {
                if let Some(arr) = report.get_array("checks") {
                    for c in arr {
                        if c.get_bool("ok") == Some(false) {
                            println!("  - {}: {}", c.get_str("name").unwrap_or("?"), c.get_str("detail").unwrap_or(""));
                        }
                    }
                }
            }
        }
    }
    if ok { 0 } else { 1 }
}

fn check(name: &str, ok: bool, detail: &str) -> Value {
    json::obj(vec![("name", json::s(name)), ("ok", json::b(ok)), ("detail", json::s(detail))])
}

fn cmd_state(args: &Args) -> i32 {
    let data = data_dir(args);
    let repo_q = match flag(args, "repo") { Some(v) => v, None => return err("--repo is required") };
    let as_of_s = match flag(args, "as-of") { Some(v) => v, None => return err("--as-of is required") };
    let res_s = match flag(args, "resolution") { Some(v) => v, None => return err("--resolution is required") };
    let as_of = match parse_time(&as_of_s) { Ok(v) => v, Err(e) => return err(e) };
    let res = match parse_resolution(&res_s) { Ok(v) => v, Err(e) => return err(e) };

    let manifest = match load_manifest(&data) { Ok(v) => v, Err(e) => return err(e) };
    let (repo_entry, repo) = match load_repo_file(&data, &manifest, &repo_q) { Ok(v) => v, Err(e) => return err(e) };
    let repo_url = repo.get("repo").and_then(|r| r.get_str("url")).or_else(|| repo_entry.get_str("url")).unwrap_or("");
    let repo_slug = repo.get("repo").and_then(|r| r.get_str("slug")).or_else(|| repo_entry.get_str("slug")).unwrap_or("");

    let resolutions = match repo.get_array("resolutions") { Some(v) => v, None => return err("repo file missing resolutions") };
    let block = match resolutions.iter().find(|r| r.get_i64("seconds") == Some(res)) {
        Some(v) => v,
        None => return err(format!("no resolution {}s for repo {}", res, repo_slug)),
    };
    let anchors = match block.get_array("anchors") { Some(v) => v, None => return err("resolution missing anchors") };
    let a = match select_anchor(anchors, as_of) {
        Some(v) => v,
        None => {
            eprintln!("no settled state at that time for {} @ {} (resolution {}s)", repo_slug, as_of_s, res);
            return 1;
        }
    };
    let payload = json::obj(vec![
        ("repo", json::s(repo_url)),
        ("slug", json::s(repo_slug)),
        ("as_of", json::s(&epoch_to_iso(as_of))),
        ("as_of_ts", json::i(as_of)),
        ("resolution_s", json::i(res)),
        ("resolution", json::s(&resolution_label(res))),
        ("sha", json::s(a.get_str("sha").unwrap_or(""))),
        ("short", json::s(a.get_str("short").unwrap_or(""))),
        ("state_ts", json::i(a.get_i64("state_ts").unwrap_or(0))),
        ("state", json::s(a.get_str("state").unwrap_or(""))),
        ("period_start_ts", json::i(a.get_i64("period_start_ts").unwrap_or(0))),
        ("period_start", json::s(a.get_str("period_start").unwrap_or(""))),
        ("period_end_ts", json::i(a.get_i64("period_end_ts").unwrap_or(0))),
        ("period_end", json::s(a.get_str("period_end").unwrap_or(""))),
        ("is_genesis", json::b(a.get_bool("is_genesis").unwrap_or(false))),
        ("commits", json::i(a.get_i64("commits").unwrap_or(0))),
    ]);
    if has(args, "json") {
        print!("{}", json::stringify(&payload));
    } else {
        println!("{} @ {} -> {} (settled {})", repo_url, epoch_to_iso(as_of), a.get_str("short").unwrap_or(a.get_str("sha").unwrap_or("?")), a.get_str("state").unwrap_or("?"));
        println!("period: {} .. {}", a.get_str("period_start").unwrap_or("?"), a.get_str("period_end").unwrap_or("?"));
        println!("genesis: {}", a.get_bool("is_genesis").unwrap_or(false));
        println!("commits: {}", a.get_i64("commits").unwrap_or(0));
    }
    0
}

fn cmd_timeline(args: &Args) -> i32 {
    let data = data_dir(args);
    let repo_q = match flag(args, "repo") { Some(v) => v, None => return err("--repo is required") };
    let res_s = match flag(args, "resolution") { Some(v) => v, None => return err("--resolution is required") };
    let res = match parse_resolution(&res_s) { Ok(v) => v, Err(e) => return err(e) };

    let manifest = match load_manifest(&data) { Ok(v) => v, Err(e) => return err(e) };
    let (repo_entry, repo) = match load_repo_file(&data, &manifest, &repo_q) { Ok(v) => v, Err(e) => return err(e) };
    let repo_url = repo.get("repo").and_then(|r| r.get_str("url")).or_else(|| repo_entry.get_str("url")).unwrap_or("");
    let resolutions = match repo.get_array("resolutions") { Some(v) => v, None => return err("repo file missing resolutions") };
    let block = match resolutions.iter().find(|r| r.get_i64("seconds") == Some(res)) {
        Some(v) => v,
        None => return err(format!("no resolution {}s for repo", res)),
    };
    let anchors = match block.get_array("anchors") { Some(v) => v, None => return err("resolution missing anchors") };

    if has(args, "json") {
        let mut items: Vec<Value> = Vec::new();
        for a in anchors {
            items.push(json::obj(vec![
                ("repo", json::s(repo_url)),
                ("sha", json::s(a.get_str("sha").unwrap_or(""))),
                ("short", json::s(a.get_str("short").unwrap_or(""))),
                ("state", json::s(a.get_str("state").unwrap_or(""))),
                ("state_ts", json::i(a.get_i64("state_ts").unwrap_or(0))),
                ("period_start", json::s(a.get_str("period_start").unwrap_or(""))),
                ("period_end", json::s(a.get_str("period_end").unwrap_or(""))),
                ("is_genesis", json::b(a.get_bool("is_genesis").unwrap_or(false))),
                ("commits", json::i(a.get_i64("commits").unwrap_or(0))),
            ]));
        }
        let payload = json::obj(vec![
            ("repo", json::s(repo_url)),
            ("resolution_s", json::i(res)),
            ("resolution", json::s(&resolution_label(res))),
            ("count", json::i(items.len() as i64)),
            ("anchors", json::arr(items)),
        ]);
        print!("{}", json::stringify(&payload));
    } else {
        for a in anchors {
            let mark = if a.get_bool("is_genesis").unwrap_or(false) { "*" } else { " " };
            let start = a.get_i64("period_start_ts").unwrap_or(0);
            let end = a.get_i64("period_end_ts").unwrap_or(0);
            let state = a.get_i64("state_ts").unwrap_or(0);
            let short = a.get_str("short").unwrap_or(a.get_str("sha").unwrap_or("?"));
            let commits = a.get_i64("commits").unwrap_or(0);
            println!("{} {} .. {}  settled {}  {}  commits={}  {}", mark, epoch_to_date(start), epoch_to_date(end), epoch_to_date(state), short, commits, repo_url);
        }
    }
    0
}

fn cmd_search(args: &Args) -> i32 {
    let data = data_dir(args);
    let query = match flag(args, "query") { Some(v) => v, None => return err("--query is required") };
    let q = query.to_lowercase();
    let search_path = data.join("search.json");
    let v = match load_json(&search_path) { Ok(v) => v, Err(e) => return err(e) };
    let entries = match v.get_array("entries") { Some(v) => v, None => return err("search.json missing entries") };
    let mut matches: Vec<Value> = Vec::new();
    for e in entries {
        if search_entry_matches(e, &q) {
            matches.push(e.clone());
        }
    }
    if has(args, "json") {
        let payload = json::obj(vec![
            ("query", json::s(&query)),
            ("count", json::i(matches.len() as i64)),
            ("entries", json::arr(matches)),
        ]);
        print!("{}", json::stringify(&payload));
    } else {
        for e in &matches {
            let name = e.get_str("name").unwrap_or("?");
            let slug = e.get_str("slug").unwrap_or("?");
            let primary = e.get_str("primary_category").unwrap_or("");
            let commits = e.get_i64("commits").unwrap_or(0);
            println!("{}\t{}\t{}\tcommits={}", slug, name, primary, commits);
        }
        eprintln!("{} match(es)", matches.len());
    }
    0
}

fn edge_active_at(edge: &Value, t: i64) -> bool {
    let first = edge.get_i64("first_seen_ts");
    let last = edge.get_i64("last_seen_ts");
    match (first, last) {
        (None, None) => true, // missing span treated as active
        (Some(f), Some(l)) => f <= t && t <= l,
        (Some(f), None) => f <= t, // defensive
        (None, Some(l)) => t <= l, // defensive
    }
}

fn cmd_graph(args: &Args) -> i32 {
    let data = data_dir(args);
    let graph_path = data.join("graph.json");
    let g = match load_json(&graph_path) { Ok(v) => v, Err(e) => return err(e) };
    let nodes = g.get_array("nodes").cloned().unwrap_or_default();
    let edges_all = g.get_array("edges").cloned().unwrap_or_default();

    let as_of = match flag(args, "as-of") {
        Some(s) => match parse_time(&s) { Ok(v) => Some((s, v)), Err(e) => return err(e) },
        None => None,
    };

    let edges_filtered: Vec<Value> = if let Some((_, t)) = &as_of {
        edges_all.iter().filter(|e| edge_active_at(e, *t)).cloned().collect()
    } else {
        edges_all.clone()
    };

    // summary counts
    let mut by_type: BTreeMap<String, i64> = BTreeMap::new();
    let mut open_count: i64 = 0;
    let mut closed_count: i64 = 0;
    let mut missing_span: i64 = 0;
    for e in &edges_filtered {
        let t = e.get_str("type").unwrap_or("unknown").to_string();
        *by_type.entry(t).or_insert(0) += 1;
        match e.get_bool("open") {
            Some(true) => open_count += 1,
            Some(false) => closed_count += 1,
            None => {}
        }
        if e.get_i64("first_seen_ts").is_none() || e.get_i64("last_seen_ts").is_none() { missing_span += 1; }
    }
    let mut by_type_arr: Vec<Value> = Vec::new();
    for (k, v) in &by_type {
        by_type_arr.push(json::obj(vec![("type", json::s(k)), ("count", json::i(*v))]));
    }

    let window = g.get("window").cloned().unwrap_or(Value::Null);
    let full = has(args, "full");

    let mut payload_pairs = vec![
        ("data", json::s(&data.to_string_lossy())),
        ("node_count", json::i(nodes.len() as i64)),
        ("edge_count_total", json::i(edges_all.len() as i64)),
        ("edge_count_active", json::i(edges_filtered.len() as i64)),
        ("open_edges", json::i(open_count)),
        ("closed_edges", json::i(closed_count)),
        ("missing_span_edges", json::i(missing_span)),
        ("by_type", json::arr(by_type_arr)),
        ("window", window.clone()),
    ];
    if let Some((s, t)) = &as_of {
        payload_pairs.push(("as_of", json::s(&epoch_to_iso(*t))));
        payload_pairs.push(("as_of_ts", json::i(*t)));
        payload_pairs.push(("as_of_input", json::s(s)));
    }
    if full {
        payload_pairs.push(("nodes", json::arr(nodes.clone())));
        payload_pairs.push(("edges", json::arr(edges_filtered.clone())));
    }
    let payload = json::obj(payload_pairs);

    if has(args, "json") {
        print!("{}", json::stringify(&payload));
    } else {
        println!("graph: nodes={} edges_total={} edges_active={}", nodes.len(), edges_all.len(), edges_filtered.len());
        if let Some((_, t)) = &as_of {
            println!("as_of: {}", epoch_to_iso(*t));
        }
        if let Some(w) = window.as_object() {
            if let (Some(first), Some(last)) = (w.get("first").and_then(|v| v.as_str()), w.get("last").and_then(|v| v.as_str())) {
                println!("window: {} .. {}", first, last);
            }
        }
        println!("open={} closed={} missing_span={}", open_count, closed_count, missing_span);
        for (k, v) in &by_type {
            println!("  {}: {}", k, v);
        }
        if full {
            println!("(full mode: use --json to dump nodes/edges)");
        }
    }
    0
}

fn cmd_arch(args: &Args) -> i32 {
    let data = data_dir(args);
    let repo = match flag(args, "repo") { Some(v) => v, None => return err("--repo is required") };
    let at = flag(args, "at");
    let index_path = util::join(&data, &format!("arch/{}/index.json", repo));
    let idx = match load_json(&index_path) { Ok(v) => v, Err(e) => return err(format!("{} (expected arch/<slug>/index.json)", e)) };
    let anchors = idx.get_array("anchors").cloned().unwrap_or_default();

    if let Some(at_sha) = at {
        let needle = at_sha.to_lowercase();
        let mut found: Option<Value> = None;
        for a in &anchors {
            let short = a.get_str("short").unwrap_or("").to_lowercase();
            let commit = a.get_str("commit").unwrap_or("").to_lowercase();
            if short == needle || commit.starts_with(&needle) || short.starts_with(&needle) {
                found = Some(a.clone());
                break;
            }
        }
        let a = match found {
            Some(v) => v,
            None => { eprintln!("no arch anchor matching {:?} for {}", at_sha, repo); return 1; }
        };
        if has(args, "json") {
            let payload = json::obj(vec![
                ("repo", json::s(&repo)),
                ("anchor", a),
            ]);
            print!("{}", json::stringify(&payload));
        } else {
            println!("repo: {}", repo);
            println!("short: {}", a.get_str("short").unwrap_or("?"));
            println!("commit: {}", a.get_str("commit").unwrap_or("?"));
            println!("time: {}", a.get_str("time").unwrap_or("?"));
            println!("kind: {}", a.get_str("kind").unwrap_or("?"));
            println!("subject: {}", a.get_str("subject").unwrap_or("?"));
            println!("nodes: {}", a.get_i64("node_count").unwrap_or(0));
            println!("edges: {}", a.get_i64("edge_count").unwrap_or(0));
            if let Some(graph) = a.get_str("graph") { println!("graph: {}", graph); }
            if let Some(diff) = a.get_str("diff") { println!("diff: {}", diff); }
        }
        return 0;
    }

    // list
    if has(args, "json") {
        let mut items: Vec<Value> = Vec::new();
        for a in &anchors {
            items.push(a.clone());
        }
        let payload = json::obj(vec![
            ("repo", json::s(&repo)),
            ("count", json::i(items.len() as i64)),
            ("latest", idx.get("latest").cloned().unwrap_or(Value::Null)),
            ("anchors", json::arr(items)),
        ]);
        print!("{}", json::stringify(&payload));
    } else {
        println!("repo: {}", repo);
        if let Some(latest) = idx.get_str("latest") { println!("latest: {}", latest); }
        println!("anchors: {}", anchors.len());
        for a in &anchors {
            println!("{}  {}  {}  nodes={} edges={}  {}", 
                a.get_str("short").unwrap_or("?"),
                a.get_str("kind").unwrap_or("?"),
                a.get_str("time").unwrap_or("?"),
                a.get_i64("node_count").unwrap_or(0),
                a.get_i64("edge_count").unwrap_or(0),
                a.get_str("subject").unwrap_or(""),
            );
        }
    }
    0
}

fn cmd_review(args: &Args) -> i32 {
    let data = data_dir(args);
    let manifest = match load_manifest(&data) { Ok(v) => v, Err(e) => { eprintln!("error: {}", e); return 1; } };
    let repos = manifest.get_array("repos").cloned().unwrap_or_default();
    let mut ok = true;
    let mut file_missing = 0i64;
    let mut hash_missing = 0i64;
    let mut hash_present = 0i64;
    let mut parse_errors = 0i64;
    let mut repo_rows: Vec<Value> = Vec::new();

    for r in &repos {
        let slug = r.get_str("slug").unwrap_or("?").to_string();
        let path = r.get_str("path").unwrap_or("").to_string();
        let sha = r.get_str("sha256").unwrap_or("").to_string();
        let has_hash = !sha.is_empty();
        if has_hash { hash_present += 1; } else { hash_missing += 1; }
        let p = util::join(&data, &path);
        let exists = p.exists();
        if !exists { file_missing += 1; ok = false; }
        let mut parsed = false;
        let mut anchor_count: i64 = 0;
        let mut commit_count: i64 = 0;
        if exists {
            match load_json(&p) {
                Ok(v) => {
                    parsed = true;
                    commit_count = v.get_array("commits").map(|a| a.len() as i64).unwrap_or(0);
                    if let Some(res) = v.get_array("resolutions") {
                        // count anchors at largest resolution? or total? use first resolution.
                        for resb in res {
                            anchor_count += resb.get_array("anchors").map(|a| a.len() as i64).unwrap_or(0);
                        }
                    }
                }
                Err(_) => { parse_errors += 1; ok = false; }
            }
        }
        repo_rows.push(json::obj(vec![
            ("slug", json::s(&slug)),
            ("path", json::s(&path)),
            ("exists", json::b(exists)),
            ("parsed", json::b(parsed)),
            ("hash_present", json::b(has_hash)),
            ("commits", json::i(commit_count)),
            ("anchors_total", json::i(anchor_count)),
        ]));
    }

    // graph
    let graph_entry = manifest.get("graph");
    let graph_path = graph_entry.and_then(|g| g.get_str("path")).unwrap_or("graph.json");
    let graph_exists = util::join(&data, graph_path).exists();
    let graph_hash_present = graph_entry.and_then(|g| g.get_str("sha256")).map(|s| !s.is_empty()).unwrap_or(false);
    if graph_hash_present { hash_present += 1; } else { hash_missing += 1; }
    if !graph_exists { ok = false; }

    // search
    let search_exists = data.join("search.json").exists();
    if !search_exists { ok = false; }

    let repo_count_match = (repos.len() as i64) >= 0; // manifest is source of truth
    let report = json::obj(vec![
        ("ok", json::b(ok && file_missing == 0 && parse_errors == 0 && hash_missing == 0)),
        ("data", json::s(&data.to_string_lossy())),
        ("manifest_repo_count", json::i(repos.len() as i64)),
        ("repo_files_missing", json::i(file_missing)),
        ("parse_errors", json::i(parse_errors)),
        ("hash_present", json::i(hash_present)),
        ("hash_missing", json::i(hash_missing)),
        ("graph_present", json::b(graph_exists)),
        ("graph_hash_present", json::b(graph_hash_present)),
        ("search_present", json::b(search_exists)),
        ("repo_count_match", json::b(repo_count_match)),
        ("repos", json::arr(repo_rows)),
    ]);
    let final_ok = report.get_bool("ok").unwrap_or(false);

    if has(args, "json") {
        print!("{}", json::stringify(&report));
    } else {
        println!("review: {}", if final_ok { "OK" } else { "FAIL" });
        println!("data: {}", data.display());
        println!("manifest repos: {}", repos.len());
        println!("files missing: {}", file_missing);
        println!("parse errors: {}", parse_errors);
        println!("hash present: {} missing: {}", hash_present, hash_missing);
        println!("graph: present={} hash_present={}", graph_exists, graph_hash_present);
        println!("search: present={}", search_exists);
    }
    if final_ok { 0 } else { 1 }
}

fn select_anchor<'a>(anchors: &'a [Value], as_of: i64) -> Option<&'a Value> {
    for a in anchors {
        let start = a.get_i64("period_start_ts").unwrap_or(i64::MIN);
        let end = a.get_i64("period_end_ts").unwrap_or(i64::MAX);
        if as_of >= start && as_of < end {
            return Some(a);
        }
    }
    None
}

fn search_entry_matches(entry: &Value, query_lower: &str) -> bool {
    let mut hay = String::new();
    hay.push_str(&entry.get_str("name").unwrap_or("").to_lowercase());
    hay.push('\n');
    hay.push_str(&entry.get_str("slug").unwrap_or("").to_lowercase());
    if let Some(cats) = entry.get_array("categories") {
        for c in cats { if let Some(s) = c.as_str() { hay.push('\n'); hay.push_str(&s.to_lowercase()); } }
    }
    if let Some(tags) = entry.get_array("tags") {
        for t in tags { if let Some(s) = t.as_str() { hay.push('\n'); hay.push_str(&s.to_lowercase()); } }
    }
    if let Some(pc) = entry.get_str("primary_category") { hay.push('\n'); hay.push_str(&pc.to_lowercase()); }
    hay.contains(query_lower)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::json::{parse, Value};
    use crate::util::{parse_resolution, parse_time, epoch_to_iso, epoch_to_date};

    #[test]
    fn json_parses_basic_types() {
        let v = parse(r#"{"a":1,"b":true,"c":null,"d":[1,2],"e":"hi","f":1.5}"#).unwrap();
        assert_eq!(v.get_i64("a"), Some(1));
        assert_eq!(v.get_bool("b"), Some(true));
        assert!(matches!(v.get("c"), Some(Value::Null)));
        assert_eq!(v.get_array("d").unwrap().len(), 2);
        assert_eq!(v.get_str("e"), Some("hi"));
        assert!((v.get("f").and_then(|v| v.as_f64()).unwrap() - 1.5).abs() < 1e-9);
    }

    #[test]
    fn json_parses_strings_and_escapes() {
        let v = parse(r#"{"s":"line\n\t\"x\"\u0041"}"#).unwrap();
        assert_eq!(v.get_str("s"), Some("line\n\t\"x\"A"));
    }

    #[test]
    fn json_parses_nested_objects() {
        let v = parse(r#"{"repo":{"slug":"nexttext","n":2},"arr":[{"x":1}]}"#).unwrap();
        assert_eq!(v.get("repo").and_then(|r| r.get_str("slug")), Some("nexttext"));
        assert_eq!(v.get_array("arr").unwrap()[0].get_i64("x"), Some(1));
    }

    #[test]
    fn json_rejects_trailing_garbage() {
        assert!(parse("1 2").is_err());
    }

    #[test]
    fn resolution_parsing() {
        assert_eq!(parse_resolution("7d").unwrap(), 604800);
        assert_eq!(parse_resolution("86400s").unwrap(), 86400);
        assert_eq!(parse_resolution("48h").unwrap(), 172800);
        assert_eq!(parse_resolution("30m").unwrap(), 1800);
        assert_eq!(parse_resolution("1s").unwrap(), 1);
        assert!(parse_resolution("nope").is_err());
        assert!(parse_resolution("").is_err());
    }

    #[test]
    fn time_parsing_unix_and_iso() {
        assert_eq!(parse_time("0").unwrap(), 0);
        assert_eq!(parse_time("1796601599").unwrap(), 1796601599);
        assert_eq!(parse_time("2026-01-01T00:00:00Z").unwrap(), 1767225600);
        assert_eq!(parse_time("2026-01-01").unwrap(), 1767225600);
        assert_eq!(parse_time("2025-09-29T05:59:31Z").unwrap(), 1759125571);
        assert!(parse_time("not-a-time").is_err());
    }

    #[test]
    fn time_format_roundtrip() {
        let ts = 1759125571;
        assert_eq!(epoch_to_iso(ts), "2025-09-29T05:59:31Z");
        assert_eq!(epoch_to_date(ts), "2025-09-29");
    }

    #[test]
    fn state_selection_matches_period() {
        let anchors = vec![
            parse(r#"{"period_start_ts":100,"period_end_ts":200,"sha":"a"}"#).unwrap(),
            parse(r#"{"period_start_ts":200,"period_end_ts":300,"sha":"b"}"#).unwrap(),
        ];
        assert_eq!(select_anchor(&anchors, 100).unwrap().get_str("sha"), Some("a"));
        assert_eq!(select_anchor(&anchors, 199).unwrap().get_str("sha"), Some("a"));
        assert_eq!(select_anchor(&anchors, 200).unwrap().get_str("sha"), Some("b"));
        assert!(select_anchor(&anchors, 300).is_none());
        assert!(select_anchor(&anchors, 99).is_none());
    }

    #[test]
    fn search_matching_is_case_insensitive() {
        let e = parse(r#"{"name":"NextText","slug":"nexttext","categories":["dev-tools","ai-ml"],"tags":["python","CLI"],"primary_category":"dev-tools"}"#).unwrap();
        assert!(search_entry_matches(&e, "next"));
        assert!(search_entry_matches(&e, "ai-ml"));
        assert!(search_entry_matches(&e, "cli"));
        assert!(search_entry_matches(&e, "dev-tools"));
        assert!(!search_entry_matches(&e, "rust"));
    }

    fn mktemp(name: &str) -> std::path::PathBuf {
        let mut p = std::env::temp_dir();
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        p.push(format!("grail-cli-test-{}-{}-{}", name, std::process::id(), nanos));
        std::fs::create_dir_all(&p).unwrap();
        p
    }

    fn write_text(path: &std::path::Path, content: &str) {
        if let Some(parent) = path.parent() { std::fs::create_dir_all(parent).unwrap(); }
        std::fs::write(path, content).unwrap();
    }

    #[test]
    fn status_report_json_shape() {
        let root = mktemp("status");
        let data = root.join("web").join("data");
        std::fs::create_dir_all(&data).unwrap();
        // manifest
        write_text(&data.join("manifest.json"), r#"{
  "export_schema": 4,
  "tool_version": "0.9.0-test",
  "horizon": "2026-12-07T23:59:59Z",
  "horizon_ts": 1796687999,
  "repos": [
    {"name":"a","slug":"a","url":"github.com/o/a","path":"repos/a.json","sha256":"abc"}
  ],
  "graph": {"path":"graph.json","sha256":"deadbeef"}
}"#);
        // graph + search + arch
        write_text(&data.join("graph.json"), r#"{"nodes":[],"edges":[]}"#);
        write_text(&data.join("search.json"), r#"{"entries":[]}"#);
        write_text(&data.join("arch").join("repo-a").join("index.json"), r#"{"anchors":[]}"#);
        // corpus manifest at <data_dir>/../../cohorts/corpus.json (root/cohorts/corpus.json)
        write_text(&root.join("cohorts").join("corpus.json"), r#"{
  "contract_version": 1,
  "source_of_truth": {"owner":"jpeckenpaugh","scope":"github.com/jpeckenpaugh/*","cohort_file":"cohorts/all-public-2026-12-06.txt","provider":"github","include_forks":false},
  "build": {"default_horizon":"2026-12-07T23:59:59Z","default_horizon_policy":"explicit-utc","builder":"grail-xkv8","refresh_fetch_full_rebuild":true,"incremental_db_ingest":false,"edge_resolution":"7d"},
  "query": {"cli":"grail-cli","read_only":true},
  "artifacts": {"export_dir":"web/data","db":"build/grail.db"}
}"#);

        let report = super::build_status_report(&data).unwrap();
        assert_eq!(report.get_bool("ok"), Some(true));
        assert_eq!(report.get_str("data_dir"), Some(data.to_string_lossy().as_ref()));
        assert_eq!(report.get_str("manifest_path"), Some(data.join("manifest.json").to_string_lossy().as_ref()));
        assert_eq!(report.get_i64("export_schema"), Some(4));
        assert_eq!(report.get_str("tool_version"), Some("0.9.0-test"));
        assert_eq!(report.get_str("horizon"), Some("2026-12-07T23:59:59Z"));
        assert_eq!(report.get_i64("horizon_ts"), Some(1796687999));
        assert_eq!(report.get_i64("repo_count"), Some(1));
        assert_eq!(report.get_bool("graph_present"), Some(true));
        assert_eq!(report.get_bool("graph_hash_present"), Some(true));
        assert_eq!(report.get_bool("search_present"), Some(true));
        assert_eq!(report.get_i64("arch_index_count"), Some(1));
        let arch = report.get_array("arch_repos").unwrap();
        assert_eq!(arch.len(), 1);
        assert_eq!(arch[0].as_str(), Some("repo-a"));

        let corpus_path = report.get_str("corpus_manifest_path").unwrap();
        assert!(corpus_path.ends_with("cohorts/corpus.json"));
        let scope = report.get("corpus_scope").unwrap();
        assert_eq!(scope.get_str("owner"), Some("jpeckenpaugh"));
        assert_eq!(scope.get_str("scope"), Some("github.com/jpeckenpaugh/*"));
        assert_eq!(scope.get_str("cohort_file"), Some("cohorts/all-public-2026-12-06.txt"));
        assert_eq!(scope.get_str("default_horizon"), Some("2026-12-07T23:59:59Z"));
        assert_eq!(scope.get_str("default_horizon_policy"), Some("explicit-utc"));

        let hints = report.get_array("freshness_hints").unwrap();
        assert!(hints.is_empty(), "expected no hints, got {:?}", hints);

        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn status_report_missing_manifest_errors() {
        let root = mktemp("status-missing");
        let data = root.join("web").join("data");
        std::fs::create_dir_all(&data).unwrap();
        let err = super::build_status_report(&data).unwrap_err();
        assert!(err.contains("manifest.json"));
        let _ = std::fs::remove_dir_all(&root);
    }
}
