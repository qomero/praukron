//! The outline of one file: its definitions, read with the engine's own
//! tree-sitter grammars and tag queries, without a store or an index.
//!
//! TypeScript (`.ts`, `.mts`, `.cts`), TSX (`.tsx`), JavaScript (`.js`,
//! `.jsx`, `.mjs`, `.cjs`), Rust (`.rs`), Go (`.go`), C (`.c`, `.h`) and
//! C++ (`.cc`, `.cpp`, `.cxx`, `.c++`, `.hpp`, `.hh`, `.hxx`, `.h++`,
//! `.ipp`, `.inl`) are outlined; any other path is refused with a reason.
//! The language is chosen from the path's extension as the engine chooses it,
//! so a `.h` file is read as C; the text is the bytes given, and nothing is
//! read from disk.

use codegraph::{extract, extract::RawSymbol, lang::Lang};
use serde_json::{json, Value};
use std::path::Path;

/// The languages this outline reads: every language the engine parses but Python.
fn outlined(lang: Lang) -> bool {
    lang.is_js_family() || matches!(lang, Lang::Rust | Lang::Go | Lang::C | Lang::Cpp)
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
/// Qualified names are the engine's names inside the file, with changes for
/// Rust, C and C++. TypeScript, TSX and JavaScript join with `.`
/// (`Class.method`, `outer.inner`); Go names a method by its receiver's type
/// (`Store.Get`, `Set.Add` for `func (s *Set[T]) Add`) and an interface
/// method by its interface (`Reader.Read`). Rust joins modules and nested
/// items with `::` as the engine does (`billing::Ledger`, `outer::inner`),
/// but a method, whether in an inherent `impl`, a trait `impl` or a trait,
/// is joined to its type with `.`: `Ledger.post`, `billing::Ledger.post`,
/// and `Ledger.fmt` for `fmt` in `impl Display for Ledger` (named by the
/// implementing type, not the trait); `Account.balance` for a method
/// declared or provided in `trait Account`.
///
/// C and C++ follow Rust: namespaces and nested definitions keep `::`
/// (`billing::Entry`, `billing::audit::check`), and a method is joined to
/// its class with `.` (`Ledger.post`, `billing::Ledger.post`). A method
/// defined outside its class is named after the scope written before its
/// name: `void Ledger::post()` inside `namespace billing` is
/// `billing::Ledger.post`, and so is `void billing::Ledger::post()` outside
/// it; `void Box<T>::put(T)` is `Box.put`. Such a definition is a method
/// when the last name of that scope starts with a capital letter or names a
/// type of the file, and otherwise a function of a namespace
/// (`detail::helper`); a scope of several names is read from the
/// definition's first line, so one whose name follows its return type on a
/// later line keeps the engine's first name only. A typedef is no scope: in
/// `typedef struct Point {...} Point;` the struct is `Point`, as is the type.
/// A destructor is named `~Ledger`, an operator `operator==`, and the
/// engine does not report a constructor declared in its class.
pub fn outline(path: &str, src: &[u8]) -> Result<Value, String> {
    let lang = Lang::from_path(Path::new(path))
        .filter(|l| outlined(*l))
        .ok_or_else(|| {
            format!("no outline for `{path}`: only TypeScript, TSX, JavaScript, Rust, Go, C and C++ files are outlined")
        })?;
    let facts = extract::extract(lang, src).map_err(|e| e.to_string())?;
    let named = qualified_names(lang, &facts.symbols);
    let symbols: Vec<Value> = facts
        .symbols
        .iter()
        .zip(named)
        .map(|(s, (qname, kind))| {
            json!({
                "kind": kind,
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

/// The qualified name and kind of each symbol, in the same order.
///
/// TypeScript, TSX, JavaScript and Go keep the engine's name and kind. A
/// parent always precedes its children, so a child's prefix is its parent's
/// new name.
fn qualified_names(lang: Lang, symbols: &[RawSymbol]) -> Vec<(String, &'static str)> {
    let mut out: Vec<(String, &'static str)> = Vec::with_capacity(symbols.len());
    for s in symbols {
        let named = match lang {
            Lang::Rust => (rust_name(s, symbols, &out), s.kind.as_str()),
            Lang::C | Lang::Cpp => c_name(lang, s, symbols, &out),
            _ => (s.local_qname.clone(), s.kind.as_str()),
        };
        out.push(named);
    }
    out
}

/// The engine's name of `s`, with its parent's new name in place of the parent's engine name.
fn under_parent(s: &RawSymbol, symbols: &[RawSymbol], out: &[(String, &'static str)]) -> String {
    if let Some(p) = s.parent.filter(|p| *p < out.len()) {
        if let Some(rest) = s.local_qname.strip_prefix(symbols[p].local_qname.as_str()) {
            if rest.starts_with("::") {
                return format!("{}{rest}", out[p].0);
            }
        }
    }
    s.local_qname.clone()
}

/// A Rust name: a method's last `::` becomes `.`, as does that of an
/// associated type or constant declared in a trait; one in an `impl` is
/// named after the implementing type (`Ledger.Item`).
fn rust_name(s: &RawSymbol, symbols: &[RawSymbol], out: &[(String, &'static str)]) -> String {
    let mut qname = under_parent(s, symbols, out);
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
    qname
}

/// A C or C++ name and kind: the parent's new name (a typedef's parent's, a
/// typedef being no scope), the scope written before the name, and the name,
/// joined with `::`, or with `.` before the name of a method.
fn c_name(
    lang: Lang,
    s: &RawSymbol,
    symbols: &[RawSymbol],
    out: &[(String, &'static str)],
) -> (String, &'static str) {
    let parent = s.parent.filter(|p| *p < out.len());
    let engine_prefix = parent.map_or("", |p| symbols[p].local_qname.as_str());
    // The engine's name without its parent's: `Ledger::post` of `billing::Ledger::post`.
    let own = s
        .local_qname
        .strip_prefix(engine_prefix)
        .unwrap_or(s.local_qname.as_str())
        .trim_start_matches("::");
    let mut scope = own
        .strip_suffix(s.name.as_str())
        .map_or("", |h| h.trim_end_matches("::"))
        .to_string();
    let mut kind = s.kind.as_str();
    if lang == Lang::Cpp && !scope.is_empty() {
        // The engine keeps the first of several scopes (`billing` of
        // `billing::Ledger::reset`); the definition's first line writes them all.
        if let Some(full) = written_scope(&s.signature, &s.name) {
            if full.starts_with(&format!("{scope}::")) {
                scope = full;
            }
        }
        let last = scope.rsplit("::").next().unwrap_or(scope.as_str());
        let class_like = last.starts_with(char::is_uppercase)
            || symbols.iter().any(|x| x.name == last && x.kind.is_type_like());
        if kind == "function" && class_like {
            kind = "method";
        }
    }
    let prefix = match parent {
        Some(p) if symbols[p].kind.as_str() == "type" => out[p]
            .0
            .rsplit_once("::")
            .map_or(String::new(), |(h, _)| h.to_string()),
        Some(p) => out[p].0.clone(),
        None => String::new(),
    };
    let head = [prefix.as_str(), scope.as_str()]
        .into_iter()
        .filter(|x| !x.is_empty())
        .collect::<Vec<_>>()
        .join("::");
    let qname = if head.is_empty() {
        s.name.clone()
    } else if kind == "method" {
        format!("{head}.{}", s.name)
    } else {
        format!("{head}::{}", s.name)
    };
    (qname, kind)
}

/// The scope written before `name` and its parameter list on `line`, with
/// template arguments and spaces removed: `billing::Ledger` for
/// `void billing::Ledger::reset() {`, `Box` for `void Box<T>::put(T value) {`.
fn written_scope(line: &str, name: &str) -> Option<String> {
    let pattern = format!("::{name}");
    for (at, _) in line.match_indices(pattern.as_str()) {
        if !line[at + pattern.len()..].trim_start().starts_with('(') {
            continue;
        }
        let mut depth = 0usize;
        let mut start = at;
        for (i, c) in line[..at].char_indices().rev() {
            match c {
                '>' => depth += 1,
                '<' if depth > 0 => depth -= 1,
                _ if depth > 0 => {}
                c if c.is_alphanumeric() || c == '_' || c == ':' => {}
                _ => break,
            }
            start = i;
        }
        let mut scope = String::new();
        let mut depth = 0usize;
        for c in line[start..at].chars() {
            match c {
                '<' => depth += 1,
                '>' if depth > 0 => depth -= 1,
                _ if depth > 0 || c.is_whitespace() => {}
                c => scope.push(c),
            }
        }
        let scope = scope.trim_start_matches("::");
        if depth == 0 && !scope.is_empty() {
            return Some(scope.to_string());
        }
    }
    None
}
