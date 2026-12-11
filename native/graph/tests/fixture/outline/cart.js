const TAX_RATE = 0.2;

class Cart {
  constructor(items) {
    this.items = items;
  }

  total() {
    return this.items.length * TAX_RATE;
  }
}

function* ids() {
  yield 1;
}

const render = function (cart) {
  return String(cart.total());
};

module.exports = { Cart, ids, render };
