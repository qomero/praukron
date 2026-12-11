#include "ledger.h"

static long clamp(long value) {
    return value < 0 ? 0 : value;
}

long ledger_balance(const ledger_t *ledger) {
    return clamp(ledger->total);
}

char **ledger_memos(const ledger_t *ledger, int *count) {
    *count = 0;
    return 0;
}

void ledger_post(ledger_t *ledger, struct entry e) {
    struct row {
        long amount;
    } r = { e.amount };
    ledger->total += r.amount;
    ledger->last = e;
}
