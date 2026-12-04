use std::io::BufRead;

const MODULUS: i64 = 1000003;

enum Expr {
    Num(i64),
    Var(usize),
    Add(Box<Expr>, Box<Expr>),
    Sub(Box<Expr>, Box<Expr>),
    Mul(Box<Expr>, Box<Expr>),
    Neg(Box<Expr>),
    Cond { test: Box<Expr>, yes: Box<Expr>, no: Box<Expr> },
}

struct Rng {
    state: i64,
}

impl Rng {
    fn next(&mut self, bound: i64) -> i64 {
        self.state = (self.state * 1103515245 + 12345) % 2147483648;
        (self.state / 65536) % bound
    }
}

fn build(depth: u32, rng: &mut Rng) -> Expr {
    use Expr::*;
    if depth == 0 {
        return if rng.next(2) == 0 { Num(rng.next(100)) } else { Var(rng.next(3) as usize) };
    }
    let op = rng.next(6);
    if op >= 5 {
        return Num(rng.next(100));
    }
    let mut child = || Box::new(build(depth - 1, rng));
    match op {
        0 => Add(child(), child()),
        1 => Sub(child(), child()),
        2 => Mul(child(), child()),
        3 => Neg(child()),
        _ => Cond { test: child(), yes: child(), no: child() },
    }
}

fn eval(e: &Expr, vars: &[i64]) -> i64 {
    use Expr::*;
    match e {
        Num(n) => *n,
        Var(i) => vars[*i],
        Add(a, b) => (eval(a, vars) + eval(b, vars)) % MODULUS,
        Sub(a, b) => (eval(a, vars) - eval(b, vars)) % MODULUS,
        Mul(a, b) => (eval(a, vars) * eval(b, vars)) % MODULUS,
        Neg(a) => -eval(a, vars),
        Cond { test, yes, no } => {
            if eval(test, vars) > 0 {
                eval(yes, vars)
            } else {
                eval(no, vars)
            }
        }
    }
}

fn simplify(e: Expr) -> Expr {
    use Expr::*;
    match e {
        Add(a, b) => match (simplify(*a), simplify(*b)) {
            (Num(0), r) => r,
            (Num(x), Num(y)) => Num((x + y) % MODULUS),
            (l, r) => Add(Box::new(l), Box::new(r)),
        },
        Sub(a, b) => Sub(Box::new(simplify(*a)), Box::new(simplify(*b))),
        Mul(a, b) => match (simplify(*a), simplify(*b)) {
            (Num(1), r) => r,
            (Num(x), Num(y)) => Num((x * y) % MODULUS),
            (l, r) => Mul(Box::new(l), Box::new(r)),
        },
        Neg(a) => match simplify(*a) {
            Num(x) => Num(-x),
            inner => Neg(Box::new(inner)),
        },
        Cond { test, yes, no } => Cond {
            test: Box::new(simplify(*test)),
            yes: Box::new(simplify(*yes)),
            no: Box::new(simplify(*no)),
        },
        same => same,
    }
}

fn size(e: &Expr) -> i64 {
    use Expr::*;
    match e {
        Num(_) | Var(_) => 1,
        Add(a, b) | Sub(a, b) | Mul(a, b) => 1 + size(a) + size(b),
        Neg(a) => 1 + size(a),
        Cond { test, yes, no } => 1 + size(test) + size(yes) + size(no),
    }
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let trees: i64 = line.trim().parse().unwrap();
    let mut rng = Rng { state: 42 };
    let mut total = 0;
    let mut nodes = 0;
    for k in 0..trees {
        let tree = simplify(build(10, &mut rng));
        nodes += size(&tree);
        for x in 0..20 {
            total = (total + eval(&tree, &[x, x * 7 - 50, k % 13])) % MODULUS;
        }
    }
    println!("{} {}", nodes, total);
}
