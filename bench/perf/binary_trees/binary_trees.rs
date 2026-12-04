use std::io::BufRead;

enum Tree {
    Leaf,
    Node(Box<Tree>, Box<Tree>),
}

fn make(depth: u32) -> Tree {
    if depth == 0 {
        Tree::Node(Box::new(Tree::Leaf), Box::new(Tree::Leaf))
    } else {
        Tree::Node(Box::new(make(depth - 1)), Box::new(make(depth - 1)))
    }
}

fn count(tree: &Tree) -> u64 {
    match tree {
        Tree::Leaf => 0,
        Tree::Node(left, right) => 1 + count(left) + count(right),
    }
}

fn main() {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let max_depth = line.trim().parse::<u32>().unwrap().max(6);
    println!("stretch {} {}", max_depth + 1, count(&make(max_depth + 1)));
    let long_lived = make(max_depth);
    for depth in (4..=max_depth).step_by(2) {
        let iterations = 1u64 << (max_depth - depth + 4);
        let total: u64 = (0..iterations).map(|_| count(&make(depth))).sum();
        println!("{} trees of depth {}: {}", iterations, depth, total);
    }
    println!("long lived {} {}", max_depth, count(&long_lived));
}
