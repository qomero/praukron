/// Engine counts the orders the shop has taken.
pub struct Engine {
    orders: usize,
}

impl Engine {
    /// Opens an engine with no orders.
    pub fn open() -> Engine {
        Engine { orders: 0 }
    }
}
