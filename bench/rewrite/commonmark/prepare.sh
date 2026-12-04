#!/bin/sh
set -eu

URL=https://github.com/commonmark/commonmark.js
TAG=0.31.2
COMMIT=cb2c2303d3550ec6ef28ceb2841f148e8761eebf
CACHE=${REWRITE_CACHE:-$HOME/.cache/zontan-native/rewrite}/commonmark

mkdir -p "$CACHE"
cd "$CACHE"
[ -d upstream ] || git clone -q "$URL" upstream
git -C upstream checkout -q "$TAG"
[ "$(git -C upstream rev-parse HEAD)" = "$COMMIT" ] || { echo "upstream $TAG is not $COMMIT" >&2; exit 1; }
if [ ! -f upstream/dist/commonmark.js ]; then
    (cd upstream && npm install --ignore-scripts --no-audit --no-fund >/dev/null && npx rollup -c >/dev/null)
fi

rm -rf cases corpus source
mkdir -p cases/spec cases/smart cases/regression cases/pathological corpus source

node - "$CACHE" <<'JS'
const fs = require("fs");
const root = process.argv[2];
const testJs = fs.readFileSync(`${root}/upstream/test/test.js`, "utf8");
const between = (from, to) => testJs.slice(testJs.indexOf(from), testJs.indexOf(to));
const load = new Function("fs",
    between("var repeat =", "var cursor =") +
    between("var extractSpecTests =", "var specTest =") +
    between("var cases = [", "var parse_and_render =") +
    "return { extractSpecTests, cases };");
const { extractSpecTests, cases } = load(fs);
const write = (suite, number, input, expected) => {
    const name = String(number).padStart(4, "0");
    fs.writeFileSync(`${root}/cases/${suite}/${name}.in`, input);
    fs.writeFileSync(`${root}/cases/${suite}/${name}.out`, expected);
};
for (const [suite, file] of [["spec", "spec"], ["smart", "smart_punct"], ["regression", "regression"]]) {
    for (const t of extractSpecTests(`${root}/upstream/test/${file}.txt`)) {
        write(suite, t.number, t.markdown.replace(/→/g, "\t"), t.html.replace(/→/g, "\t"));
    }
}
cases.forEach((t, i) => write("pathological", i + 1, t.input, t.expected));
JS

n=0
find upstream/node_modules -iname '*.md' -size +2k | sort | while read -r path; do
    iconv -f UTF-8 -t UTF-8 "$path" >/dev/null 2>&1 || continue
    n=$((n + 1))
    cp "$path" "corpus/$(printf '%04d' "$n").md"
done

cp -R upstream/lib upstream/bin upstream/README.md upstream/LICENSE source/
mkdir -p source/test source/deps
cp upstream/test/*.txt source/test/
cp upstream/node_modules/entities/lib/maps/entities.json source/deps/
cp upstream/node_modules/mdurl/encode.js source/deps/mdurl-encode.js
rm source/lib/render/xml.js

for suite in spec smart regression pathological; do
    echo "$suite $(ls cases/$suite | grep -c '\.in$')"
done
echo "corpus $(ls corpus | wc -l | tr -d ' ') files, $(cat corpus/* | wc -c | tr -d ' ') bytes"
