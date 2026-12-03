package shop

// Store holds the shop's items by name.
type Store struct {
	items map[string]int
}

// Open returns the store, creating its map on first use.
func (s *Store) Open() *Store {
	if s.items == nil {
		s.items = map[string]int{}
	}
	return s
}
