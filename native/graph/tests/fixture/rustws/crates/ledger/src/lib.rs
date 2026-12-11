//! Money and accounts: a synthetic crate for measuring the code graph.

pub mod account;
pub mod money;

pub use account::{Account, Wallet};
pub use money::{total, Money};

/// The balance of every account, summed.
pub fn net<A: Account>(accounts: &[A]) -> Money {
    let mut sum = Money::zero();
    for account in accounts {
        sum = sum.plus(account.balance());
    }
    sum
}
