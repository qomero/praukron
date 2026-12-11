package store

import "fmt"

type Reader interface {
	Read(key string) (string, error)
}

type Store struct {
	items map[string]string
}

type Set[T comparable] struct {
	items map[T]bool
}

type Key string

func New() *Store {
	return &Store{items: map[string]string{}}
}

func (s *Store) Read(key string) (string, error) {
	value, ok := s.items[key]
	if !ok {
		return "", fmt.Errorf("missing %s", key)
	}
	return value, nil
}

func (s Store) Len() int {
	return len(s.items)
}

func (s *Set[T]) Add(item T) {
	s.items[item] = true
}

const Limit = 10

var Default = New()
