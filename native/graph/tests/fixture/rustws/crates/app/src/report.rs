use ledger::Account;

/// Prints one account.
pub fn print<A: Account>(account: &A) {
    let line = account.describe();
    println!("{}", shout(&line));
}

fn shout(text: &str) -> String {
    text.to_uppercase()
}
