chain_down=d
chain_up=../
chain_i=1
while [ $chain_i -lt 256 ]; do
    chain_down="$chain_down/d"
    chain_up="$chain_up../"
    chain_i=$((chain_i + 1))
done
