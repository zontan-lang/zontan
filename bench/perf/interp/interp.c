#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define MODULUS 1000003

typedef enum {
    EXPR_NUM,
    EXPR_VAR,
    EXPR_ADD,
    EXPR_SUB,
    EXPR_MUL,
    EXPR_NEG,
    EXPR_COND
} ExprKind;

typedef struct Expr Expr;

struct Expr {
    ExprKind kind;
    union {
        int64_t number;
        size_t variable;
        struct {
            Expr *left;
            Expr *right;
        } binary;
        Expr *operand;
        struct {
            Expr *test;
            Expr *yes;
            Expr *no;
        } cond;
    };
};

typedef struct {
    int64_t state;
} Rng;

static int64_t rng_next(Rng *rng, int64_t bound) {
    rng->state = (rng->state * 1103515245 + 12345) % 2147483648;
    return (rng->state / 65536) % bound;
}

static Expr *box(Expr expr) {
    Expr *boxed = malloc(sizeof *boxed);
    *boxed = expr;
    return boxed;
}

static Expr unbox(Expr *boxed) {
    Expr expr = *boxed;
    free(boxed);
    return expr;
}

static Expr number_expr(int64_t number) {
    Expr expr = {.kind = EXPR_NUM, .number = number};
    return expr;
}

static Expr variable_expr(size_t variable) {
    Expr expr = {.kind = EXPR_VAR, .variable = variable};
    return expr;
}

static Expr binary_expr(ExprKind kind, Expr *left, Expr *right) {
    Expr expr = {.kind = kind, .binary = {left, right}};
    return expr;
}

static Expr neg_expr(Expr *operand) {
    Expr expr = {.kind = EXPR_NEG, .operand = operand};
    return expr;
}

static Expr cond_expr(Expr *test, Expr *yes, Expr *no) {
    Expr expr = {.kind = EXPR_COND, .cond = {test, yes, no}};
    return expr;
}

static Expr build(unsigned depth, Rng *rng);

static Expr *build_boxed(unsigned depth, Rng *rng) {
    return box(build(depth, rng));
}

static Expr build_binary(ExprKind kind, unsigned depth, Rng *rng) {
    Expr *left = build_boxed(depth - 1, rng);
    Expr *right = build_boxed(depth - 1, rng);
    return binary_expr(kind, left, right);
}

static Expr build(unsigned depth, Rng *rng) {
    if (depth == 0) {
        if (rng_next(rng, 2) == 0) {
            return number_expr(rng_next(rng, 100));
        }
        return variable_expr((size_t)rng_next(rng, 3));
    }
    int64_t op = rng_next(rng, 6);
    if (op >= 5) {
        return number_expr(rng_next(rng, 100));
    }
    switch (op) {
    case 0:
        return build_binary(EXPR_ADD, depth, rng);
    case 1:
        return build_binary(EXPR_SUB, depth, rng);
    case 2:
        return build_binary(EXPR_MUL, depth, rng);
    case 3:
        return neg_expr(build_boxed(depth - 1, rng));
    default: {
        Expr *test = build_boxed(depth - 1, rng);
        Expr *yes = build_boxed(depth - 1, rng);
        Expr *no = build_boxed(depth - 1, rng);
        return cond_expr(test, yes, no);
    }
    }
}

static int64_t eval(const Expr *expr, const int64_t *vars) {
    switch (expr->kind) {
    case EXPR_NUM:
        return expr->number;
    case EXPR_VAR:
        return vars[expr->variable];
    case EXPR_ADD:
        return (eval(expr->binary.left, vars) + eval(expr->binary.right, vars)) % MODULUS;
    case EXPR_SUB:
        return (eval(expr->binary.left, vars) - eval(expr->binary.right, vars)) % MODULUS;
    case EXPR_MUL:
        return (eval(expr->binary.left, vars) * eval(expr->binary.right, vars)) % MODULUS;
    case EXPR_NEG:
        return -eval(expr->operand, vars);
    case EXPR_COND:
        if (eval(expr->cond.test, vars) > 0) {
            return eval(expr->cond.yes, vars);
        }
        return eval(expr->cond.no, vars);
    }
    return 0;
}

static Expr simplify(Expr expr);

static Expr *simplify_boxed(Expr *boxed) {
    return box(simplify(unbox(boxed)));
}

static Expr simplify(Expr expr) {
    switch (expr.kind) {
    case EXPR_ADD: {
        Expr left = simplify(unbox(expr.binary.left));
        Expr right = simplify(unbox(expr.binary.right));
        if (left.kind == EXPR_NUM && left.number == 0) {
            return right;
        }
        if (left.kind == EXPR_NUM && right.kind == EXPR_NUM) {
            return number_expr((left.number + right.number) % MODULUS);
        }
        return binary_expr(EXPR_ADD, box(left), box(right));
    }
    case EXPR_SUB: {
        Expr *left = simplify_boxed(expr.binary.left);
        Expr *right = simplify_boxed(expr.binary.right);
        return binary_expr(EXPR_SUB, left, right);
    }
    case EXPR_MUL: {
        Expr left = simplify(unbox(expr.binary.left));
        Expr right = simplify(unbox(expr.binary.right));
        if (left.kind == EXPR_NUM && left.number == 1) {
            return right;
        }
        if (left.kind == EXPR_NUM && right.kind == EXPR_NUM) {
            return number_expr((left.number * right.number) % MODULUS);
        }
        return binary_expr(EXPR_MUL, box(left), box(right));
    }
    case EXPR_NEG: {
        Expr inner = simplify(unbox(expr.operand));
        if (inner.kind == EXPR_NUM) {
            return number_expr(-inner.number);
        }
        return neg_expr(box(inner));
    }
    case EXPR_COND: {
        Expr *test = simplify_boxed(expr.cond.test);
        Expr *yes = simplify_boxed(expr.cond.yes);
        Expr *no = simplify_boxed(expr.cond.no);
        return cond_expr(test, yes, no);
    }
    default:
        return expr;
    }
}

static int64_t size(const Expr *expr) {
    switch (expr->kind) {
    case EXPR_NUM:
    case EXPR_VAR:
        return 1;
    case EXPR_ADD:
    case EXPR_SUB:
    case EXPR_MUL:
        return 1 + size(expr->binary.left) + size(expr->binary.right);
    case EXPR_NEG:
        return 1 + size(expr->operand);
    case EXPR_COND:
        return 1 + size(expr->cond.test) + size(expr->cond.yes) + size(expr->cond.no);
    }
    return 0;
}

static void drop(Expr *expr);

static void drop_boxed(Expr *boxed) {
    drop(boxed);
    free(boxed);
}

static void drop(Expr *expr) {
    switch (expr->kind) {
    case EXPR_ADD:
    case EXPR_SUB:
    case EXPR_MUL:
        drop_boxed(expr->binary.left);
        drop_boxed(expr->binary.right);
        break;
    case EXPR_NEG:
        drop_boxed(expr->operand);
        break;
    case EXPR_COND:
        drop_boxed(expr->cond.test);
        drop_boxed(expr->cond.yes);
        drop_boxed(expr->cond.no);
        break;
    default:
        break;
    }
}

int main(void) {
    int64_t trees;
    if (scanf("%" SCNd64, &trees) != 1) {
        return EXIT_FAILURE;
    }
    Rng rng = {42};
    int64_t total = 0;
    int64_t nodes = 0;
    for (int64_t k = 0; k < trees; k++) {
        Expr tree = simplify(build(10, &rng));
        nodes += size(&tree);
        for (int64_t x = 0; x < 20; x++) {
            int64_t vars[3] = {x, x * 7 - 50, k % 13};
            total = (total + eval(&tree, vars)) % MODULUS;
        }
        drop(&tree);
    }
    printf("%" PRId64 " %" PRId64 "\n", nodes, total);
    return 0;
}
