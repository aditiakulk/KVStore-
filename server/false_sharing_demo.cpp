#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <thread>
#include <vector>

#ifdef PAD
struct alignas(64) Counter {
    std::atomic<long> value{0};
};
#else
struct Counter {
    std::atomic<long> value{0};
};
#endif

int main(int argc, char** argv) {
    int num_threads = argc > 1 ? std::atoi(argv[1]) : std::thread::hardware_concurrency();
    long iterations = argc > 2 ? std::atol(argv[2]) : 200'000'000L;

    std::vector<Counter> counters(num_threads);
    std::vector<std::thread> threads;

    auto start = std::chrono::steady_clock::now();

    for (int t = 0; t < num_threads; t++) {
        threads.emplace_back([&counters, t, iterations] {
            for (long i = 0; i < iterations; i++) {
                counters[t].value.fetch_add(1, std::memory_order_relaxed);
            }
        });
    }
    for (auto& th : threads) th.join();

    auto end = std::chrono::steady_clock::now();
    double seconds = std::chrono::duration<double>(end - start).count();

#ifdef PAD
    printf("padded   ");
#else
    printf("unpadded ");
#endif
    printf("threads=%d iterations_each=%ld time=%.3fs sizeof(Counter)=%zu\n",
           num_threads, iterations, seconds, sizeof(Counter));

    return 0;
}
