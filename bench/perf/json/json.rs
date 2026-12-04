use std::collections::BTreeMap;
use std::io::BufRead;

const MODULUS: i64 = 1000000007;
const LETTERS: &[u8] = b"abcdefghijklmnopqrstuvwxyz";

enum Json {
    Null,
    Flag(bool),
    Num(i64),
    Text(String),
    Arr(Vec<Json>),
    Obj(BTreeMap<String, Json>),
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

fn word(mut k: i64) -> String {
    let mut text = String::new();
    loop {
        text.push(LETTERS[(k % 26) as usize] as char);
        k /= 26;
        if k == 0 {
            return text;
        }
    }
}

fn gen_value(depth: i64, rng: &mut Rng) -> Json {
    let kind = rng.next(if depth == 0 { 4 } else { 6 });
    match kind {
        0 => Json::Num(rng.next(200000) - 100000),
        1 => Json::Text(word(rng.next(5000))),
        2 => Json::Flag(rng.next(2) == 0),
        3 => Json::Null,
        _ => {
            let count = rng.next(4);
            if kind == 4 {
                Json::Arr((0..count).map(|_| gen_value(depth - 1, rng)).collect())
            } else {
                let mut fields = BTreeMap::new();
                for _ in 0..count {
                    let key = word(rng.next(40));
                    fields.insert(key, gen_value(depth - 1, rng));
                }
                Json::Obj(fields)
            }
        }
    }
}

fn gen_record(id: i64, rng: &mut Rng) -> Json {
    let mut fields = BTreeMap::new();
    fields.insert("id".to_string(), Json::Num(id));
    fields.insert("name".to_string(), Json::Text(word(rng.next(100000))));
    let tag_count = rng.next(4);
    let tags = (0..tag_count).map(|_| Json::Text(word(rng.next(30)))).collect();
    fields.insert("tags".to_string(), Json::Arr(tags));
    fields.insert("score".to_string(), Json::Num(rng.next(1000) - 400));
    fields.insert("active".to_string(), Json::Flag(rng.next(3) != 0));
    fields.insert("meta".to_string(), gen_value(3, rng));
    Json::Obj(fields)
}

fn render(v: &Json, out: &mut String) {
    match v {
        Json::Null => out.push_str("null"),
        Json::Flag(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Num(n) => out.push_str(&n.to_string()),
        Json::Text(s) => {
            out.push('"');
            out.push_str(s);
            out.push('"');
        }
        Json::Arr(items) => {
            out.push('[');
            for (i, x) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                render(x, out);
            }
            out.push(']');
        }
        Json::Obj(fields) => {
            out.push('{');
            for (i, (k, x)) in fields.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                out.push('"');
                out.push_str(k);
                out.push_str("\":");
                render(x, out);
            }
            out.push('}');
        }
    }
}

struct Parser<'a> {
    bytes: &'a [u8],
    text: &'a str,
    pos: usize,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> u8 {
        if self.pos < self.bytes.len() { self.bytes[self.pos] } else { 0 }
    }

    fn skip_space(&mut self) {
        while self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_whitespace() {
            self.pos += 1;
        }
    }

    fn expect(&mut self, c: u8) -> Result<(), String> {
        self.skip_space();
        if self.peek() != c {
            return Err(format!("expected {} at {}", c as char, self.pos));
        }
        self.pos += 1;
        Ok(())
    }

    fn expect_word(&mut self, w: &str) -> Result<(), String> {
        if !self.bytes[self.pos..].starts_with(w.as_bytes()) {
            return Err(format!("expected {} at {}", w, self.pos));
        }
        self.pos += w.len();
        Ok(())
    }

    fn parse_string(&mut self) -> Result<String, String> {
        self.expect(b'"')?;
        let start = self.pos;
        while self.pos < self.bytes.len() && self.bytes[self.pos] != b'"' {
            self.pos += 1;
        }
        let s = self.text[start..self.pos].to_string();
        self.expect(b'"')?;
        Ok(s)
    }

    fn parse_number(&mut self) -> Result<Json, String> {
        let start = self.pos;
        if self.peek() == b'-' {
            self.pos += 1;
        }
        while self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_digit() {
            self.pos += 1;
        }
        let digits = &self.text[start..self.pos];
        digits.parse().map(Json::Num).map_err(|_| format!("bad number {}", digits))
    }

    fn parse_array(&mut self) -> Result<Json, String> {
        self.expect(b'[')?;
        let mut items = Vec::new();
        self.skip_space();
        if self.peek() == b']' {
            self.pos += 1;
            return Ok(Json::Arr(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_space();
            if self.peek() == b']' {
                self.pos += 1;
                return Ok(Json::Arr(items));
            }
            self.expect(b',')?;
        }
    }

    fn parse_object(&mut self) -> Result<Json, String> {
        self.expect(b'{')?;
        let mut fields = BTreeMap::new();
        self.skip_space();
        if self.peek() == b'}' {
            self.pos += 1;
            return Ok(Json::Obj(fields));
        }
        loop {
            self.skip_space();
            let key = self.parse_string()?;
            self.expect(b':')?;
            let value = self.parse_value()?;
            fields.insert(key, value);
            self.skip_space();
            if self.peek() == b'}' {
                self.pos += 1;
                return Ok(Json::Obj(fields));
            }
            self.expect(b',')?;
        }
    }

    fn parse_value(&mut self) -> Result<Json, String> {
        self.skip_space();
        match self.peek() {
            b'{' => self.parse_object(),
            b'[' => self.parse_array(),
            b'"' => Ok(Json::Text(self.parse_string()?)),
            b't' => self.expect_word("true").map(|_| Json::Flag(true)),
            b'f' => self.expect_word("false").map(|_| Json::Flag(false)),
            b'n' => self.expect_word("null").map(|_| Json::Null),
            c if c == b'-' || c.is_ascii_digit() => self.parse_number(),
            c => Err(format!("unexpected {} at {}", c as char, self.pos)),
        }
    }
}

#[derive(Default)]
struct Stats {
    nodes: i64,
    number_sum: i64,
    key_chars: i64,
}

fn tally(v: &Json, s: &mut Stats) {
    s.nodes += 1;
    match v {
        Json::Num(n) => s.number_sum = (s.number_sum + n + 100000) % MODULUS,
        Json::Arr(items) => items.iter().for_each(|x| tally(x, s)),
        Json::Obj(fields) => {
            for (k, x) in fields {
                s.key_chars += k.chars().count() as i64;
                tally(x, s);
            }
        }
        _ => {}
    }
}

fn group_key(fields: &BTreeMap<String, Json>) -> Option<&str> {
    let score = match fields.get("score") {
        Some(Json::Num(n)) => *n,
        _ => return None,
    };
    let active = matches!(fields.get("active"), Some(Json::Flag(true)));
    if score <= 0 || !active {
        return None;
    }
    match fields.get("tags") {
        Some(Json::Arr(tags)) => match tags.first() {
            Some(Json::Text(t)) => Some(t),
            _ => Some("none"),
        },
        _ => Some("none"),
    }
}

fn main() -> Result<(), String> {
    let mut line = String::new();
    std::io::stdin().lock().read_line(&mut line).unwrap();
    let n: i64 = line.trim().parse().unwrap();
    let mut rng = Rng { state: 11 };
    let records = Json::Arr((0..n).map(|id| gen_record(id, &mut rng)).collect());
    let mut text = String::new();
    render(&records, &mut text);
    let mut p = Parser { bytes: text.as_bytes(), text: &text, pos: 0 };
    let doc = p.parse_value()?;
    let mut again = String::new();
    render(&doc, &mut again);
    let mut stats = Stats::default();
    tally(&doc, &mut stats);
    let mut groups: BTreeMap<&str, i64> = BTreeMap::new();
    let items = match &doc {
        Json::Arr(items) => items,
        _ => return Err("document is not an array".to_string()),
    };
    for item in items {
        if let Json::Obj(fields) = item {
            if let Some(key) = group_key(fields) {
                *groups.entry(key).or_insert(0) += 1;
            }
        }
    }
    let mut best_tag = "";
    let mut best_count = 0;
    for (k, v) in &groups {
        if *v > best_count {
            best_tag = k;
            best_count = *v;
        }
    }
    println!(
        "{} {} {} {} {} {} {} {}",
        text.len(),
        again == text,
        stats.nodes,
        stats.number_sum,
        stats.key_chars,
        groups.len(),
        best_tag,
        best_count
    );
    Ok(())
}
