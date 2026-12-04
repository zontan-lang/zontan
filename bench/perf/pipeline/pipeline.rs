use std::io::BufRead;

const REGIONS: i64 = 8;

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

struct Order {
    id: i64,
    region: i64,
    status: i64,
    qty: i64,
    price: i64,
}

fn generate(count: usize) -> Vec<Order> {
    let mut rng = Rng { state: 7 };
    (0..count as i64)
        .map(|id| {
            let region = rng.next(REGIONS);
            let status = rng.next(3);
            let qty = 1 + rng.next(100);
            let price = 1 + rng.next(10000);
            Order { id, region, status, qty, price }
        })
        .collect()
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: usize = line.trim().parse().unwrap();
    let orders = generate(n);
    let revenue: i64 = orders.iter().filter(|o| o.status == 1).map(|o| o.qty * o.price).sum();
    let by_region: Vec<i64> = (0..REGIONS)
        .map(|r| orders.iter().filter(|o| o.region == r).map(|o| o.qty).sum())
        .collect();
    let bulk = orders.iter().filter(|o| o.qty >= 50).filter(|o| o.price >= 5000).count();
    let peak = orders.iter().map(|o| o.price * 9 / 10).filter(|p| p % 7 == 3).fold(0, i64::max);
    let dollars: f64 = orders.iter().map(|o| o.price as f64 / 100.0).filter(|&x| x > 50.0).sum();
    let last = orders.iter().filter(|o| o.status == 2).map(|o| o.id).fold(0, i64::max);
    let regions: Vec<String> = by_region.iter().map(|q| q.to_string()).collect();
    println!("{} {} {} {} {} {}", revenue, bulk, peak, dollars, last, regions.join(","));
}
