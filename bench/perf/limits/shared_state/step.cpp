#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <thread>
#include <vector>

int main(int argc, char** argv) {
    long tasks = atol(argv[1]), steps = atol(argv[2]);
    std::mutex lock;
    long total = 0;
    auto start = std::chrono::steady_clock::now();
    std::vector<std::thread> workers;
    for (long t = 0; t < tasks; t++) {
        workers.emplace_back([&] { for (long i = 0; i < steps; i++) { std::lock_guard<std::mutex> g(lock); total += i % 7; } });
    }
    for (auto& w : workers) w.join();
    long ns = std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now() - start).count();
    printf("tasks %ld steps %ld ns_per_step %ld\n", tasks, steps, ns / (tasks * steps));
}
