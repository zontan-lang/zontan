package field

func FromLimbs(l0, l1, l2, l3, l4 uint64) *Element {
	return &Element{l0, l1, l2, l3, l4}
}
