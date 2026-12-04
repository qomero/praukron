- `engine map` resolves a Go method with a receiver (`Store.Open`) and a Rust
  method in an `impl` block (`Engine::open`) under their type. The engine
  stores such a method with no parent and names the type in its `container`
  column; the match places the method under the one symbol of its file with
  that name, or under the container alone when the file holds none. Where two
  symbols of the file carry the name, nothing is guessed, and a bare method
  name matches as before.
