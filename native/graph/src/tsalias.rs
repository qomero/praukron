//! Path aliases of `tsconfig.json` and `jsconfig.json` for the engine's resolver.
//!
//! The pinned engine reads `compilerOptions.paths` and `baseUrl` from the
//! `tsconfig.json` at the repository root only, without `extends`, and only
//! when the file is plain JSON apart from whole-line comments. An import such
//! as `from "@/lib/auth"` in `web/src/app/page.ts`, governed by
//! `web/tsconfig.json`, is therefore left unresolved, and so is every call of a
//! name it imports.
//!
//! After the engine has indexed a repository, [`apply`] reads each JavaScript
//! or TypeScript import the way the TypeScript compiler would: the nearest
//! `tsconfig.json` (or `jsconfig.json`) above the importing file, its `extends`
//! chain by relative path, comments and trailing commas allowed. When an alias
//! names a file the engine indexed, and the engine did not already resolve the
//! import to that file, the import's specifier is rewritten in the store to the
//! relative path of that file, the original is kept in the edge's `extra` as
//! `specifier`, and the engine's own resolver runs again over the repository.
//! The engine then resolves the import, and every call through it, exactly as
//! it resolves a relative import, with the confidence it gives one.
//!
//! Anything that does not fit leaves the store untouched: an import that
//! matches no alias, an alias whose targets name no indexed file, a project
//! without such a file, and a configuration file that cannot be read or
//! parsed. An `extends` that names a package (not a relative path) is not
//! followed.

use codegraph::resolve::ResolveStats;
use codegraph::store::Store;
use serde_json::Value;
use std::collections::HashMap;
use std::path::{Path, PathBuf};

/// Extensions tried after a path an alias names, in the compiler's order.
const EXTENSIONS: [&str; 9] = [".ts", ".tsx", ".d.ts", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs"];

/// How many `extends` links are followed before giving up.
const MAX_EXTENDS: usize = 8;

/// The options of one configuration file, after its `extends` chain.
#[derive(Clone, Default)]
struct Options {
    /// `baseUrl`, as a repository-relative directory.
    base_url: Option<String>,
    /// `paths`, and the directory of the file that declared them.
    paths: Option<(Vec<(String, Vec<String>)>, String)>,
}

/// Rewrites, in every repository of `store`, the JavaScript and TypeScript
/// imports that a path alias resolves to an indexed file, then lets the engine
/// resolve each such repository again. Returns how many imports were rewritten,
/// and the root and new resolve statistics of each repository resolved again.
pub fn apply(store: &mut Store) -> Result<(usize, Vec<(PathBuf, ResolveStats)>), String> {
    let repos: Vec<(i64, PathBuf)> = store
        .repos()
        .map_err(|e| e.to_string())?
        .into_iter()
        .map(|r| (r.id, r.root))
        .collect();
    let mut total = 0;
    let mut resolved = Vec::new();
    for (repo_id, root) in repos {
        let n = apply_repo(store, repo_id, &root)?;
        if n > 0 {
            let stats = codegraph::resolve::resolve_repo(store, repo_id, &root).map_err(|e| e.to_string())?;
            resolved.push((root, stats));
            total += n;
        }
    }
    Ok((total, resolved))
}

fn apply_repo(store: &mut Store, repo_id: i64, root: &Path) -> Result<usize, String> {
    let mut files: HashMap<String, i64> = HashMap::new();
    {
        let mut st = store
            .conn()
            .prepare("SELECT id, path FROM files WHERE repo_id = ?1")
            .map_err(|e| e.to_string())?;
        let rows = st
            .query_map([repo_id], |r| Ok((r.get::<_, i64>(0)?, r.get::<_, String>(1)?)))
            .map_err(|e| e.to_string())?;
        for row in rows {
            let (id, path) = row.map_err(|e| e.to_string())?;
            files.insert(path, id);
        }
    }
    let mut imports: Vec<(i64, String, String, Option<i64>, Option<String>)> = Vec::new();
    {
        let mut st = store
            .conn()
            .prepare(
                "SELECT e.id, f.path, e.name, e.to_file, e.extra FROM edges e JOIN files f ON f.id = e.file_id \
                 WHERE e.repo_id = ?1 AND e.kind = 'import' \
                 AND f.lang IN ('typescript', 'tsx', 'javascript') ORDER BY e.id",
            )
            .map_err(|e| e.to_string())?;
        let rows = st
            .query_map([repo_id], |r| {
                Ok((
                    r.get::<_, i64>(0)?,
                    r.get::<_, String>(1)?,
                    r.get::<_, String>(2)?,
                    r.get::<_, Option<i64>>(3)?,
                    r.get::<_, Option<String>>(4)?,
                ))
            })
            .map_err(|e| e.to_string())?;
        for row in rows {
            let row = row.map_err(|e| e.to_string())?;
            if !row.2.is_empty() && !row.2.starts_with('.') && !row.2.starts_with('/') {
                imports.push(row);
            }
        }
    }
    if imports.is_empty() {
        return Ok(0);
    }

    let mut configs = Configs { root, nearest: HashMap::new(), loaded: HashMap::new() };
    let mut rewrites: Vec<(i64, String, String)> = Vec::new();
    for (edge_id, path, specifier, to_file, extra) in imports {
        let dir = parent(&path).to_string();
        let Some(options) = configs.nearest(&dir) else { continue };
        let Some(target) = resolve(&options, &specifier, &files) else { continue };
        if to_file == files.get(&target).copied() {
            continue;
        }
        let mut extra: Value = extra
            .as_deref()
            .and_then(|x| serde_json::from_str(x).ok())
            .unwrap_or_else(|| Value::Object(Default::default()));
        let Some(object) = extra.as_object_mut() else { continue };
        object.insert("specifier".into(), Value::String(specifier));
        rewrites.push((edge_id, relative(&dir, &target), extra.to_string()));
    }
    if rewrites.is_empty() {
        return Ok(0);
    }
    let tx = store.conn_mut().transaction().map_err(|e| e.to_string())?;
    {
        let mut st = tx
            .prepare("UPDATE edges SET name = ?2, extra = ?3 WHERE id = ?1")
            .map_err(|e| e.to_string())?;
        for (id, name, extra) in &rewrites {
            st.execute((id, name, extra)).map_err(|e| e.to_string())?;
        }
    }
    tx.commit().map_err(|e| e.to_string())?;
    Ok(rewrites.len())
}

/// The configuration files of one repository, read once each.
struct Configs<'a> {
    root: &'a Path,
    /// Directory -> the options that govern it (none: no usable file above it).
    nearest: HashMap<String, Option<Options>>,
    /// Configuration file -> its options (none: unreadable or not an object).
    loaded: HashMap<String, Option<Options>>,
}

impl Configs<'_> {
    /// The options of the nearest `tsconfig.json` or `jsconfig.json` at or
    /// above `dir`, or none when that file is unusable or there is none.
    fn nearest(&mut self, dir: &str) -> Option<Options> {
        if let Some(found) = self.nearest.get(dir) {
            return found.clone();
        }
        let mut found = None;
        let mut hit = false;
        for name in ["tsconfig.json", "jsconfig.json"] {
            let file = join(dir, name);
            if self.root.join(&file).exists() {
                found = self.load(&file, 0);
                hit = true;
                break;
            }
        }
        if !hit && !dir.is_empty() {
            found = self.nearest(parent(dir));
        }
        self.nearest.insert(dir.to_string(), found.clone());
        found
    }

    fn load(&mut self, file: &str, depth: usize) -> Option<Options> {
        if let Some(done) = self.loaded.get(file) {
            return done.clone();
        }
        // Marked first, so a cycle of `extends` ends here.
        self.loaded.insert(file.to_string(), None);
        let text = codegraph::util::read_repo_file(
            self.root,
            &self.root.join(file),
            codegraph::util::MAX_REPO_FILE_BYTES,
        )?;
        let value: Value = serde_json::from_str(&strip_jsonc(&text)).ok()?;
        let object = value.as_object()?;
        let dir = parent(file).to_string();

        let mut options = Options::default();
        let parents: Vec<&str> = match object.get("extends") {
            Some(Value::String(s)) => vec![s.as_str()],
            Some(Value::Array(a)) => a.iter().filter_map(Value::as_str).collect(),
            _ => Vec::new(),
        };
        if depth < MAX_EXTENDS {
            for p in parents {
                // A package name is not followed; only a relative path is.
                if !(p.starts_with("./") || p.starts_with("../")) {
                    continue;
                }
                let Some(base) = normalize(&join(&dir, p)) else { continue };
                let candidates = if base.ends_with(".json") { vec![base] } else { vec![base.clone(), format!("{base}.json")] };
                if let Some(next) = candidates.into_iter().find(|c| self.root.join(c).is_file()) {
                    if let Some(inherited) = self.load(&next, depth + 1) {
                        if inherited.base_url.is_some() {
                            options.base_url = inherited.base_url;
                        }
                        if inherited.paths.is_some() {
                            options.paths = inherited.paths;
                        }
                    }
                }
            }
        }
        if let Some(compiler) = object.get("compilerOptions").and_then(Value::as_object) {
            if let Some(base) = compiler.get("baseUrl").and_then(Value::as_str) {
                options.base_url = normalize(&join(&dir, base));
            }
            if let Some(paths) = compiler.get("paths").and_then(Value::as_object) {
                let entries: Vec<(String, Vec<String>)> = paths
                    .iter()
                    .map(|(k, v)| {
                        let targets: Vec<String> = v
                            .as_array()
                            .map(|a| a.iter().filter_map(|t| t.as_str().map(str::to_string)).collect())
                            .unwrap_or_default();
                        (k.clone(), targets)
                    })
                    .collect();
                options.paths = Some((entries, dir.clone()));
            }
        }
        self.loaded.insert(file.to_string(), Some(options.clone()));
        Some(options)
    }
}

/// The indexed file an import specifier names through `options`, if any.
fn resolve(options: &Options, specifier: &str, files: &HashMap<String, i64>) -> Option<String> {
    if let Some((entries, paths_dir)) = &options.paths {
        // An exact pattern first, then the wildcard pattern with the longest prefix.
        let mut best: Option<(usize, &Vec<String>, String)> = None;
        for (pattern, targets) in entries {
            match pattern.split_once('*') {
                None if pattern == specifier => {
                    best = Some((usize::MAX, targets, String::new()));
                    break;
                }
                None => {}
                Some((prefix, suffix)) => {
                    if suffix.contains('*') {
                        continue;
                    }
                    if specifier.len() >= prefix.len() + suffix.len()
                        && specifier.starts_with(prefix)
                        && specifier.ends_with(suffix)
                        && best.as_ref().map_or(true, |b| prefix.len() > b.0)
                    {
                        let star = specifier[prefix.len()..specifier.len() - suffix.len()].to_string();
                        best = Some((prefix.len(), targets, star));
                    }
                }
            }
        }
        if let Some((_, targets, star)) = best {
            let base = options.base_url.as_deref().unwrap_or(paths_dir);
            for target in targets {
                if target.matches('*').count() > 1 {
                    continue;
                }
                let Some(path) = normalize(&join(base, &target.replacen('*', &star, 1))) else { continue };
                if let Some(found) = probe(&path, files) {
                    return Some(found);
                }
            }
            return None;
        }
    }
    // A bare specifier is also looked up under `baseUrl`, as the compiler does.
    let base = options.base_url.as_deref()?;
    probe(&normalize(&join(base, specifier))?, files)
}

/// The indexed file at `path`, with the usual extensions, or its `index` file.
fn probe(path: &str, files: &HashMap<String, i64>) -> Option<String> {
    if path.is_empty() {
        return None;
    }
    if files.contains_key(path) {
        return Some(path.to_string());
    }
    for ext in EXTENSIONS {
        let candidate = format!("{path}{ext}");
        if files.contains_key(&candidate) {
            return Some(candidate);
        }
    }
    for ext in EXTENSIONS {
        let candidate = format!("{path}/index{ext}");
        if files.contains_key(&candidate) {
            return Some(candidate);
        }
    }
    None
}

/// `path` relative to `dir`, both repository-relative, starting `./` or `../`.
fn relative(dir: &str, path: &str) -> String {
    let from: Vec<&str> = dir.split('/').filter(|s| !s.is_empty()).collect();
    let to: Vec<&str> = path.split('/').filter(|s| !s.is_empty()).collect();
    let common = from.iter().zip(&to).take_while(|(a, b)| a == b).count();
    let mut parts: Vec<&str> = vec![".."; from.len() - common];
    parts.extend(&to[common..]);
    let joined = parts.join("/");
    if joined.starts_with("..") {
        joined
    } else {
        format!("./{joined}")
    }
}

fn parent(path: &str) -> &str {
    path.rfind('/').map_or("", |i| &path[..i])
}

fn join(dir: &str, path: &str) -> String {
    if dir.is_empty() {
        path.to_string()
    } else {
        format!("{dir}/{path}")
    }
}

/// Resolves `.` and `..`; none when the path leaves the repository or is absolute.
fn normalize(path: &str) -> Option<String> {
    let path = path.replace('\\', "/");
    if path.starts_with('/') {
        return None;
    }
    let mut out: Vec<&str> = Vec::new();
    for seg in path.split('/') {
        match seg {
            "" | "." => {}
            ".." => {
                out.pop()?;
            }
            s => out.push(s),
        }
    }
    Some(out.join("/"))
}

/// JSON with comments and trailing commas (as `tsc` reads it) made plain JSON.
fn strip_jsonc(text: &str) -> String {
    let chars: Vec<char> = text.trim_start_matches('\u{feff}').chars().collect();
    let mut out = String::with_capacity(chars.len());
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '"' {
            out.push(c);
            i += 1;
            while i < chars.len() {
                out.push(chars[i]);
                if chars[i] == '\\' && i + 1 < chars.len() {
                    out.push(chars[i + 1]);
                    i += 2;
                    continue;
                }
                i += 1;
                if chars[i - 1] == '"' {
                    break;
                }
            }
        } else if c == '/' && chars.get(i + 1) == Some(&'/') {
            while i < chars.len() && chars[i] != '\n' {
                i += 1;
            }
        } else if c == '/' && chars.get(i + 1) == Some(&'*') {
            i += 2;
            while i < chars.len() && !(chars[i] == '*' && chars.get(i + 1) == Some(&'/')) {
                i += 1;
            }
            i += 2;
            out.push(' ');
        } else {
            out.push(c);
            i += 1;
        }
    }
    // Trailing commas: a comma followed only by whitespace before `}` or `]`.
    let chars: Vec<char> = out.chars().collect();
    let mut plain = String::with_capacity(chars.len());
    let mut in_string = false;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if in_string {
            plain.push(c);
            if c == '\\' && i + 1 < chars.len() {
                plain.push(chars[i + 1]);
                i += 2;
                continue;
            }
            if c == '"' {
                in_string = false;
            }
        } else if c == '"' {
            in_string = true;
            plain.push(c);
        } else if c == ',' {
            let next = chars[i + 1..].iter().find(|ch| !ch.is_whitespace());
            if !matches!(next, Some('}') | Some(']')) {
                plain.push(c);
            }
        } else {
            plain.push(c);
        }
        i += 1;
    }
    plain
}
