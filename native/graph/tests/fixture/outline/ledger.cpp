#include <string>

namespace billing {

struct Entry {
  long amount;
  std::string memo;
};

class Ledger {
 public:
  void post(long amount) {
    total_ += amount;
  }
  void post(const Entry& entry);
  long balance() const;
  void reset();
  virtual ~Ledger() = default;
  bool operator==(const Ledger& other) const;

 private:
  long total_ = 0;
};

void Ledger::post(const Entry& entry) {
  post(entry.amount);
}

long Ledger::balance() const {
  return total_;
}

enum class Status { Open, Closed };

using Amount = long;

namespace audit {

bool check(const Ledger& ledger) {
  return ledger.balance() >= 0;
}

}  // namespace audit

}  // namespace billing

void billing::Ledger::reset() {
  total_ = 0;
}

bool billing::Ledger::operator==(const Ledger& other) const {
  return total_ == other.total_;
}

template <typename T>
class Box {
 public:
  T get() const { return value_; }
  void put(T value);

 private:
  T value_;
};

template <typename T>
void Box<T>::put(T value) {
  value_ = value;
}

namespace detail {
int twice(int value);
}

int detail::twice(int value) {
  return value * 2;
}

int main() {
  billing::Ledger ledger;
  ledger.post(Box<long>().get());
  return detail::twice(0);
}
