set -e
T="$1"
rm -rf "$T"
mkdir -p "$T/t/data/sub/deeper" "$T/t/data/emptydir" "$T/t/secret"
T=$(cd "$T" && pwd -P)
echo alpha > "$T/t/data/a.txt"
echo beta > "$T/t/data/sub/b.txt"
echo gamma > "$T/t/data/sub/deeper/c.txt"
echo s > "$T/t/secret/s.txt"
cd "$T/t"
ln -s data/a.txt granted
cd "$T/t/data"
ln -s ../secret out
ln -s sub inside
ln -s inside chain1
ln -s chain1 chain2
ln -s /etc abs
ln -s loop loop
ln -s ../../secret/s.txt sub/up
ln -s .. sub/selfup
ln -s "$T/t/data/a.txt" absin
ln -s . dotlink
ln -s sub/.. uplink
ln -s ../data/a.txt outback
ln -s .. rootup
ln -s sub dirlink
ln -s sub/deeper b2
ln -s b2/.. a2
ln -s new tl
ln -s nothing.txt dangling
ln -s ../secret/none.txt dangling_out
ln -s a.txt/ slashfile
ln -s sub/ slashdir
i=0
prev=a.txt
while [ $i -lt 42 ]; do
    ln -s $prev c$i
    prev=c$i
    i=$((i + 1))
done
if [ "${2:-}" = deep ]; then
    mkdir -p "$T/t/data/$3"
    ln -s "$T/t/data/new" tabs
fi
