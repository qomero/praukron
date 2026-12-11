use std::fmt;

pub struct Ledger {
    total: i64,
}

pub enum Entry {
    Credit(i64),
    Debit(i64),
}

pub trait Account {
    type Unit;

    fn balance(&self) -> i64;

    fn describe(&self) -> String {
        format!("{}", self.balance())
    }
}

impl Ledger {
    pub fn new() -> Self {
        Ledger { total: 0 }
    }

    pub fn post(&mut self, entry: Entry) {
        self.total += match entry {
            Entry::Credit(v) => v,
            Entry::Debit(v) => -v,
        };
    }
}

impl Account for Ledger {
    type Unit = i64;

    fn balance(&self) -> i64 {
        self.total
    }
}

impl fmt::Display for Ledger {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.total)
    }
}

pub type Amount = i64;

pub mod audit {
    pub struct Check<T> {
        pub item: T,
    }

    impl<T: Clone> Check<T> {
        pub fn pass(&self) -> T {
            self.item.clone()
        }
    }

    pub fn run() -> bool {
        fn inner() -> bool {
            true
        }
        inner()
    }
}

macro_rules! twice {
    ($e:expr) => {
        $e * 2
    };
}

pub const LIMIT: i64 = 100;
