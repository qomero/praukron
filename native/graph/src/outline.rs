//! The outline of one file: its definitions, read with the engine's own
//! tree-sitter grammars and tag queries, without a store or an index.
//!
//! Only TypeScript (`.ts`, `.mts`, `.cts`), TSX (`.tsx`) and JavaScript
//! (`.js`, `.jsx`, `.mjs`, `.cjs`) are outlined; any other path is refused
//! with a reason. The language is chosen from the path's extension, the text
//! is the bytes given, and nothing is read from disk.

use codegraph::{extract, lang::Lang};
use serde_json::{json, Value};
use std::path::Path;

/// The definitions of `src`, read as the language `path` names.
///
/// Each definition carries its kind (the engine's: `function`, `method`,
/// `class`, `interface`, `type`, `enum`, `module`, `const`, `var`), its
/// simple and qualified names (qualified inside the file, `Class.method`),
/// its 1-based start and end lines, and the index of the definition it sits
/// in. `has_errors` says the grammar met a syntax error; `limited` that the
/// engine bounded its reading, so a definition may be missing.
pub fn outline(path: &str, src: &[u8]) -> Result<Value, String> {
    let lang = Lang::from_path(Path::new(path))
        .filter(|l| l.is_js_family())
        .ok_or_else(|| format!("no outline for `{path}`: only TypeScript, TSX and JavaScript files are outlined"))?;
    let facts = extract::extract(lang, src).map_err(|e| e.to_string())?;
    let symbols: Vec<Value> = facts
        .symbols
        .iter()
        .map(|s| {
            json!({
                "kind": s.kind.as_str(),
                "name": s.name,
                "qname": s.local_qname,
                "start_line": s.start_line,
                "end_line": s.end_line,
                "parent": s.parent,
            })
        })
        .collect();
    Ok(json!({
        "path": path,
        "lang": lang.as_str(),
        "lines": facts.lines,
        "has_errors": facts.has_errors,
        "limited": facts.limited,
        "symbols": symbols,
    }))
}
