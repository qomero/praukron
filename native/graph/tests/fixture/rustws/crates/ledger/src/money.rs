use std::ops::Add;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Money {
    cents: i64,
}

impl Money {
    pub fn zero() -> Self {
        Money::from_cents(0)
    }

    pub fn from_cents(cents: i64) -> Self {
        Money { cents }
    }

    pub fn plus(self, other: Money) -> Money {
        Money::from_cents(self.cents + other.cents)
    }

    pub fn cents(&self) -> i64 {
        self.cents
    }
}

impl Add for Money {
    type Output = Money;

    fn add(self, other: Money) -> Money {
        self.plus(other)
    }
}

/// Every amount converted and summed.
pub fn total<T: Into<Money>>(items: Vec<T>) -> Money {
    items.into_iter().map(Into::into).fold(Money::zero(), |a, b| a + b)
}

impl From<i64> for Money {
    fn from(cents: i64) -> Self {
        Money::from_cents(cents)
    }
}
