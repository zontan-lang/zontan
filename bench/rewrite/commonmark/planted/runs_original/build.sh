#!/bin/sh
cd "$(dirname "$0")" || exit 1
node_bin=$(command -v node)
printf "#!/bin/sh\nexec %s original/bin/commonmark \"\$@\"\n" "$node_bin" > commonmark
chmod +x commonmark
