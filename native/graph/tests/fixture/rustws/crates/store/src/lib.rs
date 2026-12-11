//! Keyed storage over the ledger crate.

pub mod memory;

/// A keyed store of values.
pub trait Store<K, V> {
    fn put(&mut self, key: K, value: V);

    fn get(&self, key: &K) -> Option<&V>;

    fn has(&self, key: &K) -> bool {
        self.get(key).is_some()
    }
}

/// Puts every pair into `store`.
pub fn fill<K, V, S: Store<K, V>>(store: &mut S, pairs: Vec<(K, V)>) {
    for (key, value) in pairs {
        store.put(key, value);
    }
}
