export interface Invoice {
  id: string;
  total(): number;
}

export type Currency = "EUR" | "USD";

export enum Status {
  Open,
  Paid,
}

export class Ledger {
  post(amount: number): number {
    return amount;
  }

  private void(entry: Invoice): void {
    return;
  }
}

export function helper(value: number): number {
  return value * 2;
}

const fetchAll = async (): Promise<number> => {
  function inner(): number {
    return 1;
  }
  return inner();
};

namespace Tools {
  export function slug(text: string): string {
    return text;
  }
}
