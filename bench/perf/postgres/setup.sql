create table accounts (id bigint primary key, name text not null, balance bigint not null);
insert into accounts select i, 'account ' || i, i * 3 from generate_series(1, 10000) i;
create table items (id bigint primary key, name text not null, score double precision not null, active boolean not null, created_at timestamptz not null, amount numeric(12, 2) not null);
insert into items select i, 'item ' || i, i * 0.5, i % 3 = 0, timestamptz '2026-01-01 00:00:00+00' + i * interval '1 second', (i % 1000) * 1.25 from generate_series(1, 200000) i;
create table ledger (id bigserial primary key, account bigint not null, amount bigint not null, note text not null);
vacuum analyze;
