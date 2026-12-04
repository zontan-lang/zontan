#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define REGIONS 8

typedef struct {
    int64_t state;
} Rng;

static int64_t rng_next(Rng *rng, int64_t bound) {
    rng->state = (rng->state * 1103515245 + 12345) % 2147483648;
    return (rng->state / 65536) % bound;
}

typedef struct {
    int64_t id;
    int64_t region;
    int64_t status;
    int64_t qty;
    int64_t price;
} Order;

static Order *generate(size_t count) {
    Rng rng = {7};
    Order *orders = malloc(count * sizeof *orders);
    for (size_t index = 0; index < count; index++) {
        int64_t region = rng_next(&rng, REGIONS);
        int64_t status = rng_next(&rng, 3);
        int64_t qty = 1 + rng_next(&rng, 100);
        int64_t price = 1 + rng_next(&rng, 10000);
        Order order = {(int64_t)index, region, status, qty, price};
        orders[index] = order;
    }
    return orders;
}

static int64_t revenue_of_status_one(const Order *orders, size_t count) {
    int64_t revenue = 0;
    for (size_t i = 0; i < count; i++) {
        if (orders[i].status == 1) {
            revenue += orders[i].qty * orders[i].price;
        }
    }
    return revenue;
}

static int64_t quantity_in_region(const Order *orders, size_t count, int64_t region) {
    int64_t quantity = 0;
    for (size_t i = 0; i < count; i++) {
        if (orders[i].region == region) {
            quantity += orders[i].qty;
        }
    }
    return quantity;
}

static size_t bulk_order_count(const Order *orders, size_t count) {
    size_t bulk = 0;
    for (size_t i = 0; i < count; i++) {
        if (orders[i].qty >= 50 && orders[i].price >= 5000) {
            bulk++;
        }
    }
    return bulk;
}

static int64_t peak_discounted_price(const Order *orders, size_t count) {
    int64_t peak = 0;
    for (size_t i = 0; i < count; i++) {
        int64_t discounted = orders[i].price * 9 / 10;
        if (discounted % 7 == 3) {
            peak = discounted > peak ? discounted : peak;
        }
    }
    return peak;
}

static double dollars_above_fifty(const Order *orders, size_t count) {
    double dollars = 0.0;
    for (size_t i = 0; i < count; i++) {
        double amount = (double)orders[i].price / 100.0;
        if (amount > 50.0) {
            dollars += amount;
        }
    }
    return dollars;
}

static int64_t last_id_with_status_two(const Order *orders, size_t count) {
    int64_t last = 0;
    for (size_t i = 0; i < count; i++) {
        if (orders[i].status == 2) {
            last = orders[i].id > last ? orders[i].id : last;
        }
    }
    return last;
}

static void format_shortest(char *buffer, size_t size, double value) {
    char scientific[40];
    int digits = 1;
    for (; digits < 17; digits++) {
        snprintf(scientific, sizeof scientific, "%.*e", digits - 1, value);
        if (strtod(scientific, NULL) == value) {
            break;
        }
    }
    snprintf(scientific, sizeof scientific, "%.*e", digits - 1, value);
    int exponent = atoi(strchr(scientific, 'e') + 1);
    int decimals = digits - 1 - exponent;
    snprintf(buffer, size, "%.*f", decimals > 0 ? decimals : 0, value);
}

int main(void) {
    size_t n;
    if (scanf("%zu", &n) != 1) {
        return EXIT_FAILURE;
    }
    Order *orders = generate(n);
    int64_t revenue = revenue_of_status_one(orders, n);
    int64_t by_region[REGIONS];
    for (int64_t region = 0; region < REGIONS; region++) {
        by_region[region] = quantity_in_region(orders, n, region);
    }
    size_t bulk = bulk_order_count(orders, n);
    int64_t peak = peak_discounted_price(orders, n);
    double dollars = dollars_above_fifty(orders, n);
    int64_t last = last_id_with_status_two(orders, n);
    char dollars_text[64];
    format_shortest(dollars_text, sizeof dollars_text, dollars);
    char regions_text[REGIONS * 24];
    size_t used = 0;
    for (int region = 0; region < REGIONS; region++) {
        used += (size_t)snprintf(regions_text + used, sizeof regions_text - used, region == 0 ? "%" PRId64 : ",%" PRId64, by_region[region]);
    }
    printf("%" PRId64 " %zu %" PRId64 " %s %" PRId64 " %s\n", revenue, bulk, peak, dollars_text, last, regions_text);
    free(orders);
    return 0;
}
