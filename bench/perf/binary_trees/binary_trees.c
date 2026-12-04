#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct Tree Tree;

struct Tree {
    Tree *left;
    Tree *right;
};

static Tree leaf(void) {
    Tree tree = {NULL, NULL};
    return tree;
}

static Tree node(Tree *left, Tree *right) {
    Tree tree = {left, right};
    return tree;
}

static bool is_leaf(const Tree *tree) {
    return tree->left == NULL;
}

static Tree *box(Tree tree) {
    Tree *boxed = malloc(sizeof *boxed);
    *boxed = tree;
    return boxed;
}

static Tree make(unsigned depth) {
    if (depth == 0) {
        Tree *left = box(leaf());
        Tree *right = box(leaf());
        return node(left, right);
    }
    Tree *left = box(make(depth - 1));
    Tree *right = box(make(depth - 1));
    return node(left, right);
}

static uint64_t count(const Tree *tree) {
    if (is_leaf(tree)) {
        return 0;
    }
    return 1 + count(tree->left) + count(tree->right);
}

static void drop_boxed(Tree *boxed) {
    if (!is_leaf(boxed)) {
        drop_boxed(boxed->left);
        drop_boxed(boxed->right);
    }
    free(boxed);
}

static void drop(Tree *tree) {
    if (is_leaf(tree)) {
        return;
    }
    drop_boxed(tree->left);
    drop_boxed(tree->right);
}

static uint64_t count_and_drop(Tree tree) {
    uint64_t nodes = count(&tree);
    drop(&tree);
    return nodes;
}

int main(void) {
    unsigned requested_depth;
    if (scanf("%u", &requested_depth) != 1) {
        return EXIT_FAILURE;
    }
    unsigned max_depth = requested_depth > 6 ? requested_depth : 6;
    printf("stretch %u %" PRIu64 "\n", max_depth + 1, count_and_drop(make(max_depth + 1)));
    Tree long_lived = make(max_depth);
    for (unsigned depth = 4; depth <= max_depth; depth += 2) {
        uint64_t iterations = UINT64_C(1) << (max_depth - depth + 4);
        uint64_t total = 0;
        for (uint64_t i = 0; i < iterations; i++) {
            total += count_and_drop(make(depth));
        }
        printf("%" PRIu64 " trees of depth %u: %" PRIu64 "\n", iterations, depth, total);
    }
    printf("long lived %u %" PRIu64 "\n", max_depth, count(&long_lived));
    drop(&long_lived);
    return 0;
}
