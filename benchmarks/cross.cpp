// Offline snapshot replay. Input bounds and ordering checked by the Python loader.
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>

using i64 = std::int64_t;
struct Level { i64 price, size; };  // cents, 1e-8 base units
struct Event {
    i64 ms, slot;
    Level bids[10], asks[10];  // zero-padded
};
static_assert(sizeof(Event) == 42 * sizeof(i64));

constexpr i64 budget = 1000LL * 100 * 100000000;
constexpr i64 lot[] = {1000, 10000, 100000};
enum Decision : unsigned char { stale, no_gap, shallow, erased, fees, below, qualified };

static i64 walk(const Level (&levels)[10], i64 qty) {
    i64 value = 0;
    for (const auto &level : levels) {
        const auto fill = std::min(qty, level.size);
        value += fill * level.price;
        qty -= fill;
        if (!qty) return value;
    }
    return 0;
}

static Decision update(const Event &e, std::array<const Event*,6> &books, i64 fee) {
    books[e.slot] = &e;
    const auto peer = books[e.slot ^ 1];
    if (!peer || e.ms - peer->ms > 250) return stale;
    auto buy = &e, sell = peer;
    if (buy->asks[0].price >= sell->bids[0].price) std::swap(buy, sell);
    if (buy->asks[0].price >= sell->bids[0].price) return no_gap;
    const auto step = lot[e.slot / 2];
    const auto qty = budget / buy->asks[0].price / step * step;
    const auto cost = walk(buy->asks, qty);
    const auto proceeds = walk(sell->bids, qty);
    if (!cost || !proceeds) return shallow;
    if (proceeds <= cost) return erased;
    const auto net = (proceeds-cost)*10000 - fee*(cost+proceeds);
    if (net <= 0) return fees;
    return net < 15*cost ? below : qualified;
}

// Each invocation starts cold with respect to book state. Optional timing records
// contiguous blocks, keeping clock reads outside individual event processing.
extern "C" void replay(const Event *events, i64 n, i64 fee, unsigned char *out,
                       i64 block, i64 *durations) {
    using Clock = std::chrono::steady_clock;
    std::array<const Event*,6> books{};
    for (i64 start=0; start<n; start+=block) {
        const auto end = std::min(n,start+block);
        const auto t = durations ? Clock::now() : Clock::time_point{};
        for (auto i=start; i<end; ++i) out[i] = update(events[i],books,fee);
        if (durations) durations[start/block] =
            std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();
    }
}
