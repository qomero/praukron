//! The outline of one file: its definitions, read with the engine's own
//! tree-sitter grammars and tag queries, without a store or an index.
//!
//! TypeScript (`.ts`, `.mts`, `.cts`), TSX (`.tsx`), JavaScript (`.js`,
//! `.jsx`, `.mjs`, `.cjs`), Rust (`.rs`) and Go (`.go`) are outlined; any
//! other path is refused with a reason. The language is chosen from the
//! path's extension, the text is the bytes given, and nothing is read from
//! disk.

use codegraph::{extract, lang::Lang};
use serde_json::{json, Value};
use std::path::Path;

/// The languages this outline reads.
fn outlined(lang: Lang) -> bool {
    lang.is_js_family() || matches!(lang, Lang::Rust | Lang::Go)
}

/// The definitions of `src`, read as the language `path` names.
///
/// Each definition carries its kind (the engine's: `function`, `method`,
/// `class`, `struct`, `interface`, `trait`, `type`, `enum`, `module`,
/// `macro`, `const`, `var`), its simple and qualified names, its 1-based
/// start and end lines, and the index of the definition it sits in.
/// `has_errors` says the grammar met a syntax error; `limited` that the
/// engine bounded its reading, so a definition may be missing.
///
/// Qualified names are the engine's names inside the file, with one change
/// for Rust. TypeScript, TSX and JavaScript join with `.` (`Class.method`,
/// `outer.inner`); Go names a method by its receiver's type
/// (`Store.Get`, `Set.Add` for `func (s *Set[T]) Add`) and an interface
/// method by its interface (`Reader.Read`). Rust joins modules and nested
/// items with `::` as the engine does (`billing::Ledger`, `outer::inner`),
/// but a method, whether in an inherent `impl`, a trait `impl` or a trait,
/// is joined to its type with `.`: `Ledger.post`, `billing::Ledger.post`,
/// and `Ledger.fmt` for `fmt` in `impl Display for Ledger` (named by the
/// implementing type, not the trait); `Account.balance` for a method
/// declared or provided in `trait Account`.
pub fn outline(path: &str, src: &[u8]) -> Result<Value, String> {
    let lang = Lang::from_path(Path::new(path))
        .filter(|l| outlined(*l))
        .ok_or_else(|| {
            format!("no outline for `{path}`: only TypeScript, TSX, JavaScript, Rust and Go files are outlined")
        })?;
    let facts = extract::extract(lang, src).map_err(|e| e.to_string())?;
    let qnames = qualified_names(lang, &facts.symbols);
    let symbols: Vec<Value> = facts
        .symbols
        .iter()
        .zip(qnames)
        .map(|(s, qname)| {
            json!({
                "kind": s.kind.as_str(),
                "name": s.name,
                "qname": qname,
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

/// The qualified name of each symbol, in the same order.
///
/// Every language but Rust keeps the engine's name. In Rust a method's last
/// `::` becomes `.`, as does that of an associated type or constant declared
/// in a trait; one in an `impl` is named after the implementing type
/// (`Ledger.Item`); and an item nested in a renamed definition takes its
/// parent's new name as its prefix. A parent always precedes its children.
fn qualified_names(lang: Lang, symbols: &[extract::RawSymbol]) -> Vec<String> {
    let mut out: Vec<String> = Vec::with_capacity(symbols.len());
    for s in symbols {
        if lang != Lang::Rust {
            out.push(s.local_qname.clone());
            continue;
        }
        let mut qname = s.local_qname.clone();
        if let Some(p) = s.parent.filter(|p| *p < out.len()) {
            let engine_parent = &symbols[p].local_qname;
            if let Some(rest) = qname.strip_prefix(engine_parent.as_str()) {
                if rest.starts_with("::") {
                    qname = format!("{}{rest}", out[p]);
                }
            }
        }
        let in_trait = s.parent.is_some_and(|p| symbols[p].kind.as_str() == "trait");
        let head = qname.strip_suffix(s.name.as_str()).map(str::to_string);
        if let Some(head) = head {
            if (s.kind.as_str() == "method" && s.container.is_some()) || in_trait {
                // `Type::method`, `Trait::Output`: the engine names the type already.
                if let Some(h) = head.strip_suffix("::") {
                    qname = format!("{h}.{}", s.name);
                }
            } else if let Some(ty) = &s.container {
                // An associated type or constant of an `impl`: the engine leaves the type out.
                qname = format!("{head}{ty}.{}", s.name);
            }
        }
        out.push(qname);
    }
    out
}
