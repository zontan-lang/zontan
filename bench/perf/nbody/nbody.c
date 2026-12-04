#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BODY_COUNT 5

static const double SOLAR_MASS = 39.47841760435743;
static const double DAYS_PER_YEAR = 365.24;

typedef struct {
    double x, y, z;
    double vx, vy, vz;
    double mass;
} Body;

static Body planet(double x, double y, double z, double vx, double vy, double vz, double mass) {
    Body body = {x, y, z, vx * DAYS_PER_YEAR, vy * DAYS_PER_YEAR, vz * DAYS_PER_YEAR, mass * SOLAR_MASS};
    return body;
}

static void initial_bodies(Body bodies[BODY_COUNT]) {
    bodies[0] = planet(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0);
    bodies[1] = planet(4.84143144246472090, -1.16032004402742839, -0.103622044471123109,
        0.00166007664274403694, 0.00769901118419740425, -0.0000690460016972063023,
        0.000954791938424326609);
    bodies[2] = planet(8.34336671824457987, 4.12479856412430479, -0.403523417114321381,
        -0.00276742510726862411, 0.00499852801234917238, 0.0000230417297573763929,
        0.000285885980666130812);
    bodies[3] = planet(12.8943695621391310, -15.1111514016986312, -0.223307578892655734,
        0.00296460137564761618, 0.00237847173959480950, -0.0000296589568540237556,
        0.0000436624404335156298);
    bodies[4] = planet(15.3796971148509165, -25.9193146099879641, 0.179258772950371181,
        0.00268067772490389322, 0.00162824170038242295, -0.0000951592254519715870,
        0.0000515138902046611451);
}

static void offset_momentum(Body *bodies, size_t count) {
    double px = 0.0, py = 0.0, pz = 0.0;
    for (size_t i = 0; i < count; i++) {
        px += bodies[i].vx * bodies[i].mass;
        py += bodies[i].vy * bodies[i].mass;
        pz += bodies[i].vz * bodies[i].mass;
    }
    bodies[0].vx = -px / SOLAR_MASS;
    bodies[0].vy = -py / SOLAR_MASS;
    bodies[0].vz = -pz / SOLAR_MASS;
}

static void advance(Body *bodies, size_t count, double dt) {
    for (size_t i = 0; i < count; i++) {
        for (size_t j = i + 1; j < count; j++) {
            double dx = bodies[i].x - bodies[j].x;
            double dy = bodies[i].y - bodies[j].y;
            double dz = bodies[i].z - bodies[j].z;
            double d2 = dx * dx + dy * dy + dz * dz;
            double mag = dt / (d2 * sqrt(d2));
            double mi = bodies[i].mass * mag;
            double mj = bodies[j].mass * mag;
            bodies[i].vx -= dx * mj;
            bodies[i].vy -= dy * mj;
            bodies[i].vz -= dz * mj;
            bodies[j].vx += dx * mi;
            bodies[j].vy += dy * mi;
            bodies[j].vz += dz * mi;
        }
    }
    for (size_t i = 0; i < count; i++) {
        bodies[i].x += dt * bodies[i].vx;
        bodies[i].y += dt * bodies[i].vy;
        bodies[i].z += dt * bodies[i].vz;
    }
}

static double energy(const Body *bodies, size_t count) {
    double e = 0.0;
    for (size_t i = 0; i < count; i++) {
        const Body *b = &bodies[i];
        e += 0.5 * b->mass * (b->vx * b->vx + b->vy * b->vy + b->vz * b->vz);
        for (size_t j = i + 1; j < count; j++) {
            const Body *c = &bodies[j];
            double dx = b->x - c->x, dy = b->y - c->y, dz = b->z - c->z;
            e -= b->mass * c->mass / sqrt(dx * dx + dy * dy + dz * dz);
        }
    }
    return e;
}

static void print_shortest(double value) {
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
    printf("%.*f\n", decimals > 0 ? decimals : 0, value);
}

int main(void) {
    size_t steps;
    if (scanf("%zu", &steps) != 1) {
        return EXIT_FAILURE;
    }
    Body bodies[BODY_COUNT];
    initial_bodies(bodies);
    offset_momentum(bodies, BODY_COUNT);
    print_shortest(energy(bodies, BODY_COUNT));
    for (size_t step = 0; step < steps; step++) {
        advance(bodies, BODY_COUNT, 0.01);
    }
    print_shortest(energy(bodies, BODY_COUNT));
    return 0;
}
