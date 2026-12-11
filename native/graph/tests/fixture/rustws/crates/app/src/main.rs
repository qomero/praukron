mod report;

use ledger::{net, Account, Money, Wallet};
use store::memory::{wallets, Memory};
use store::{fill, Store};

fn main() {
    let memory = wallets(&["ann", "bo"]);
    let mut prices: Memory<&str, Money> = Memory::new();
    fill(&mut prices, vec![("tea", Money::from_cents(250))]);
    let mut wallet = Wallet::new("cy");
    wallet.deposit(Money::from(300));
    if prices.has(&"tea") {
        report::print(&wallet);
    }
    let all = vec![wallet];
    println!("{} {}", memory.len(), net(&all).cents());
}
