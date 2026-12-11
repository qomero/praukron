#ifndef LEDGER_H
#define LEDGER_H

#define LEDGER_LIMIT 100
#define LEDGER_MAX(a, b) ((a) > (b) ? (a) : (b))

struct entry {
    long amount;
    const char *memo;
};

typedef struct ledger {
    long total;
    struct entry last;
} ledger_t;

typedef enum { OPEN, CLOSED } status_t;

union value {
    long whole;
    double part;
};

long ledger_balance(const ledger_t *ledger);

#endif
