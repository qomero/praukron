use std::collections::HashMap;
use std::hash::Hash;

use ledger::{Account, Money, Wallet};

use crate::Store;

pub struct Memory<K, V> {
    items: HashMap<K, V>,
}

impl<K: Eq + Hash, V> Memory<K, V> {
    pub fn new() -> Self {
        Memory { items: HashMap::new() }
    }

    pub fn len(&self) -> usize {
        self.items.len()
    }
}

impl<K: Eq + Hash, V> Store<K, V> for Memory<K, V> {
    fn put(&mut self, key: K, value: V) {
        self.items.insert(key, value);
    }

    fn get(&self, key: &K) -> Option<&V> {
        self.items.get(key)
    }
}

/// A store of wallets by owner, each opened with one deposit.
pub fn wallets(owners: &[&str]) -> Memory<String, Wallet> {
    let mut memory = Memory::new();
    for owner in owners {
        let mut wallet = Wallet::new(owner);
        wallet.deposit(Money::from_cents(100));
        memory.put(wallet.owner().to_string(), wallet);
    }
    memory
}
