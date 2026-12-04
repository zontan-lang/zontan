package main

import (
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
)

const maxDepth = 50
const maxSteps = 10000

type tinyError struct{ message string }

func fail(format string, args ...any) {
	panic(tinyError{fmt.Sprintf(format, args...)})
}

type token struct {
	kind string
	text string
	num  int64
	pos  int
}

var keywords = map[string]bool{"let": true, "if": true, "else": true, "while": true, "fn": true,
	"return": true, "print": true, "true": true, "false": true}

var twoCharSymbols = map[string]bool{"==": true, "!=": true, "<=": true, ">=": true, "&&": true, "||": true}

func isNameStart(ch byte) bool {
	return ch == '_' || (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z')
}

func isDigit(ch byte) bool { return ch >= '0' && ch <= '9' }

func tokenize(source string) []token {
	var tokens []token
	i := 0
	for i < len(source) {
		ch := source[i]
		switch {
		case ch == ' ' || ch == '\t' || ch == '\n':
			i++
		case ch == '#':
			for i < len(source) && source[i] != '\n' {
				i++
			}
		case isDigit(ch):
			start := i
			for i < len(source) && isDigit(source[i]) {
				i++
			}
			n, _ := strconv.ParseInt(source[start:i], 10, 64)
			tokens = append(tokens, token{kind: "num", num: n, pos: start})
		case isNameStart(ch):
			start := i
			for i < len(source) && (isNameStart(source[i]) || isDigit(source[i])) {
				i++
			}
			word := source[start:i]
			kind := "id"
			if keywords[word] {
				kind = "kw"
			}
			tokens = append(tokens, token{kind: kind, text: word, pos: start})
		case i+1 < len(source) && twoCharSymbols[source[i:i+2]]:
			tokens = append(tokens, token{kind: "sym", text: source[i : i+2], pos: i})
			i += 2
		case strings.IndexByte("+-*/%<>!=(){},;", ch) >= 0:
			tokens = append(tokens, token{kind: "sym", text: string(ch), pos: i})
			i++
		default:
			r := []rune(source[i:])[0]
			fail("unexpected character %c at %d", r, len([]rune(source[:i])))
		}
	}
	return tokens
}

type expr struct {
	kind  string
	op    string
	name  string
	pos   int
	value value
	args  []*expr
}

type stmt struct {
	kind      string
	name      string
	pos       int
	expr      *expr
	body      []*stmt
	otherwise []*stmt
}

type function struct {
	params []string
	body   []*stmt
}

type parser struct {
	tokens []token
	at     int
}

func (p *parser) peek(offset int) *token {
	if p.at+offset < len(p.tokens) {
		return &p.tokens[p.at+offset]
	}
	return nil
}

func (p *parser) unexpected() {
	t := p.peek(0)
	if t == nil {
		fail("unexpected end")
	}
	fail("unexpected token at %d", t.pos)
}

func (p *parser) isSym(symbol string, offset int) bool {
	t := p.peek(offset)
	return t != nil && t.kind == "sym" && t.text == symbol
}

func (p *parser) isKw(word string) bool {
	t := p.peek(0)
	return t != nil && t.kind == "kw" && t.text == word
}

func (p *parser) expectSym(symbol string) {
	if !p.isSym(symbol, 0) {
		p.unexpected()
	}
	p.at++
}

func (p *parser) ident() token {
	t := p.peek(0)
	if t == nil || t.kind != "id" {
		p.unexpected()
	}
	p.at++
	return *t
}

func (p *parser) program() (map[string]function, []*stmt) {
	functions := map[string]function{}
	var duplicate *token
	var statements []*stmt
	for p.peek(0) != nil {
		if !p.isKw("fn") {
			statements = append(statements, p.stmt(false))
			continue
		}
		p.at++
		name := p.ident()
		p.expectSym("(")
		var params []string
		if !p.isSym(")", 0) {
			params = append(params, p.ident().text)
			for p.isSym(",", 0) {
				p.at++
				params = append(params, p.ident().text)
			}
		}
		p.expectSym(")")
		body := p.block(true)
		if _, seen := functions[name.text]; seen && duplicate == nil {
			duplicate = &name
		}
		if duplicate == nil {
			functions[name.text] = function{params, body}
		}
	}
	if duplicate != nil {
		fail("duplicate function %s at %d", duplicate.text, duplicate.pos)
	}
	return functions, statements
}

func (p *parser) block(inFunction bool) []*stmt {
	p.expectSym("{")
	var statements []*stmt
	for !p.isSym("}", 0) {
		if p.peek(0) == nil {
			fail("unexpected end")
		}
		statements = append(statements, p.stmt(inFunction))
	}
	p.at++
	return statements
}

func (p *parser) stmt(inFunction bool) *stmt {
	t := p.peek(0)
	if t == nil {
		fail("unexpected end")
	}
	switch {
	case t.kind == "kw" && t.text == "let":
		p.at++
		name := p.ident()
		p.expectSym("=")
		e := p.expr()
		p.expectSym(";")
		return &stmt{kind: "let", name: name.text, expr: e}
	case t.kind == "id" && p.isSym("=", 1):
		p.at += 2
		e := p.expr()
		p.expectSym(";")
		return &stmt{kind: "assign", name: t.text, pos: t.pos, expr: e}
	case t.kind == "kw" && t.text == "print":
		p.at++
		e := p.expr()
		p.expectSym(";")
		return &stmt{kind: "print", expr: e}
	case t.kind == "kw" && t.text == "if":
		return p.ifStmt(inFunction)
	case t.kind == "kw" && t.text == "while":
		p.at++
		cond := p.expr()
		return &stmt{kind: "while", pos: t.pos, expr: cond, body: p.block(inFunction)}
	case t.kind == "kw" && t.text == "return" && inFunction:
		p.at++
		e := p.expr()
		p.expectSym(";")
		return &stmt{kind: "return", expr: e}
	}
	e := p.expr()
	p.expectSym(";")
	return &stmt{kind: "expr", expr: e}
}

func (p *parser) ifStmt(inFunction bool) *stmt {
	pos := p.peek(0).pos
	p.at++
	cond := p.expr()
	then := p.block(inFunction)
	var otherwise []*stmt
	if p.isKw("else") {
		p.at++
		if p.isKw("if") {
			otherwise = []*stmt{p.ifStmt(inFunction)}
		} else {
			otherwise = p.block(inFunction)
		}
	}
	return &stmt{kind: "if", pos: pos, expr: cond, body: then, otherwise: otherwise}
}

func (p *parser) binaryLevel(operators []string, operand func() *expr, chain bool) *expr {
	left := operand()
	for {
		t := p.peek(0)
		if t == nil || t.kind != "sym" || !contains(operators, t.text) {
			return left
		}
		p.at++
		left = &expr{kind: "bin", op: t.text, pos: t.pos, args: []*expr{left, operand()}}
		if !chain {
			return left
		}
	}
}

func contains(items []string, item string) bool {
	for _, candidate := range items {
		if candidate == item {
			return true
		}
	}
	return false
}

func (p *parser) expr() *expr { return p.binaryLevel([]string{"||"}, p.conj, true) }
func (p *parser) conj() *expr { return p.binaryLevel([]string{"&&"}, p.compare, true) }
func (p *parser) compare() *expr {
	return p.binaryLevel([]string{"==", "!=", "<", "<=", ">", ">="}, p.sum, false)
}
func (p *parser) sum() *expr     { return p.binaryLevel([]string{"+", "-"}, p.product, true) }
func (p *parser) product() *expr { return p.binaryLevel([]string{"*", "/", "%"}, p.unary, true) }

func (p *parser) unary() *expr {
	if p.isSym("-", 0) || p.isSym("!", 0) {
		t := p.peek(0)
		p.at++
		return &expr{kind: "un", op: t.text, pos: t.pos, args: []*expr{p.unary()}}
	}
	return p.primary()
}

func (p *parser) primary() *expr {
	t := p.peek(0)
	if t == nil {
		fail("unexpected end")
	}
	switch {
	case t.kind == "num":
		p.at++
		return &expr{kind: "lit", value: value{num: t.num}}
	case t.kind == "kw" && (t.text == "true" || t.text == "false"):
		p.at++
		return &expr{kind: "lit", value: value{isBool: true, flag: t.text == "true"}}
	case t.kind == "id":
		p.at++
		if !p.isSym("(", 0) {
			return &expr{kind: "var", name: t.text, pos: t.pos}
		}
		p.at++
		var args []*expr
		if !p.isSym(")", 0) {
			args = append(args, p.expr())
			for p.isSym(",", 0) {
				p.at++
				args = append(args, p.expr())
			}
		}
		p.expectSym(")")
		return &expr{kind: "call", name: t.text, pos: t.pos, args: args}
	case t.kind == "sym" && t.text == "(":
		p.at++
		inner := p.expr()
		p.expectSym(")")
		return inner
	}
	p.unexpected()
	return nil
}

type value struct {
	isBool bool
	flag   bool
	num    int64
}

func (v value) String() string {
	if v.isBool {
		return strconv.FormatBool(v.flag)
	}
	return strconv.FormatInt(v.num, 10)
}

type returned struct{ value value }

type machine struct {
	functions map[string]function
	steps     int
	depth     int
	out       *strings.Builder
}

type scope = map[string]value

func (m *machine) runBlock(statements []*stmt, scopes []scope) {
	scopes = append(scopes, scope{})
	for _, s := range statements {
		m.runStmt(s, scopes)
	}
}

func (m *machine) runStmt(s *stmt, scopes []scope) {
	if m.steps >= maxSteps {
		fail("step limit")
	}
	m.steps++
	switch s.kind {
	case "let":
		scopes[len(scopes)-1][s.name] = m.eval(s.expr, scopes)
	case "assign":
		v := m.eval(s.expr, scopes)
		for i := len(scopes) - 1; i >= 0; i-- {
			if _, ok := scopes[i][s.name]; ok {
				scopes[i][s.name] = v
				return
			}
		}
		fail("unknown variable %s at %d", s.name, s.pos)
	case "print":
		m.out.WriteString(m.eval(s.expr, scopes).String() + "\n")
	case "if":
		if m.condition(s.expr, s.pos, scopes) {
			m.runBlock(s.body, scopes)
		} else {
			m.runBlock(s.otherwise, scopes)
		}
	case "while":
		for m.condition(s.expr, s.pos, scopes) {
			m.runBlock(s.body, scopes)
		}
	case "return":
		panic(returned{m.eval(s.expr, scopes)})
	default:
		m.eval(s.expr, scopes)
	}
}

func (m *machine) condition(e *expr, pos int, scopes []scope) bool {
	return expectBool(m.eval(e, scopes), pos)
}

func expectInt(v value, pos int) int64 {
	if v.isBool {
		fail("type mismatch at %d", pos)
	}
	return v.num
}

func expectBool(v value, pos int) bool {
	if !v.isBool {
		fail("type mismatch at %d", pos)
	}
	return v.flag
}

func (m *machine) eval(e *expr, scopes []scope) value {
	switch e.kind {
	case "lit":
		return e.value
	case "var":
		for i := len(scopes) - 1; i >= 0; i-- {
			if v, ok := scopes[i][e.name]; ok {
				return v
			}
		}
		fail("unknown variable %s at %d", e.name, e.pos)
	case "un":
		v := m.eval(e.args[0], scopes)
		if e.op == "-" {
			return value{num: -expectInt(v, e.pos)}
		}
		return value{isBool: true, flag: !expectBool(v, e.pos)}
	case "bin":
		return m.binary(e, scopes)
	}
	return m.call(e, scopes)
}

func (m *machine) binary(e *expr, scopes []scope) value {
	left := m.eval(e.args[0], scopes)
	if e.op == "&&" || e.op == "||" {
		if left.isBool && left.flag == (e.op == "||") {
			return left
		}
		right := m.eval(e.args[1], scopes)
		expectBool(left, e.pos)
		return value{isBool: true, flag: expectBool(right, e.pos)}
	}
	right := m.eval(e.args[1], scopes)
	if e.op == "==" || e.op == "!=" {
		if left.isBool != right.isBool {
			fail("type mismatch at %d", e.pos)
		}
		return value{isBool: true, flag: (left == right) == (e.op == "==")}
	}
	a, b := expectInt(left, e.pos), expectInt(right, e.pos)
	switch e.op {
	case "+":
		return value{num: a + b}
	case "-":
		return value{num: a - b}
	case "*":
		return value{num: a * b}
	case "/", "%":
		if b == 0 {
			fail("division by zero at %d", e.pos)
		}
		if e.op == "/" {
			return value{num: a / b}
		}
		return value{num: a % b}
	case "<":
		return value{isBool: true, flag: a < b}
	case "<=":
		return value{isBool: true, flag: a <= b}
	case ">":
		return value{isBool: true, flag: a > b}
	}
	return value{isBool: true, flag: a >= b}
}

func (m *machine) call(e *expr, scopes []scope) (result value) {
	f, ok := m.functions[e.name]
	if !ok {
		fail("unknown function %s at %d", e.name, e.pos)
	}
	if len(f.params) != len(e.args) {
		fail("wrong arity at %d: expected %d, given %d", e.pos, len(f.params), len(e.args))
	}
	frame := scope{}
	for i, arg := range e.args {
		frame[f.params[i]] = m.eval(arg, scopes)
	}
	if m.depth >= maxDepth {
		fail("stack overflow at %d", e.pos)
	}
	m.depth++
	defer func() {
		m.depth--
		if r := recover(); r != nil {
			done, isReturn := r.(returned)
			if !isReturn {
				panic(r)
			}
			result = done.value
		}
	}()
	m.runBlock(f.body, []scope{frame})
	return value{}
}

func run(source string, out *strings.Builder) (message string) {
	defer func() {
		if r := recover(); r != nil {
			failure, isTiny := r.(tinyError)
			if !isTiny {
				panic(r)
			}
			message = failure.message
		}
	}()
	p := &parser{tokens: tokenize(source)}
	functions, statements := p.program()
	m := &machine{functions: functions, out: out}
	global := []scope{{}}
	for _, s := range statements {
		m.runStmt(s, global)
	}
	return ""
}

func main() {
	source, _ := io.ReadAll(os.Stdin)
	var out strings.Builder
	message := run(string(source), &out)
	os.Stdout.WriteString(out.String())
	if message != "" {
		fmt.Fprintf(os.Stderr, "error: %s\n", message)
		os.Exit(1)
	}
}
