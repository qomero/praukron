use crate::money::Money;

pub trait Account {
    fn balance(&self) -> Money;

    fn owner(&self) -> &str;

    fn describe(&self) -> String {
        format!("{}: {}", self.owner(), self.balance().cents())
    }
}

pub struct Wallet {
    pub owner: String,
    pub entries: Vec<Money>,
}

impl Wallet {
    pub fn new(owner: &str) -> Self {
        Wallet { owner: owner.to_string(), entries: Vec::new() }
    }

    pub fn deposit(&mut self, amount: Money) {
        self.entries.push(amount);
    }
}

impl Account for Wallet {
    fn balance(&self) -> Money {
        crate::money::total(self.entries.clone())
    }

    fn owner(&self) -> &str {
        &self.owner
    }
}

impl From<Money> for i64 {
    fn from(money: Money) -> i64 {
        money.cents()
    }
}
