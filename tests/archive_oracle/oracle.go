package main

import (
	"archive/tar"
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"math/rand"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

type entry struct {
	kind   string
	name   string
	size   int
	mode   int
	nanos  int64
	target string
	sum    string
}

func (e entry) line() string {
	return strings.Join([]string{
		e.kind, hex.EncodeToString([]byte(e.name)), strconv.Itoa(e.size), strconv.Itoa(e.mode),
		strconv.FormatInt(e.nanos, 10), hex.EncodeToString([]byte(e.target)), e.sum,
	}, ",")
}

func digest(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func cleaned(name string) (string, bool) {
	isDir := strings.HasSuffix(name, "/")
	parts := []string{}
	for _, part := range strings.Split(name, "/") {
		if part != "" && part != "." {
			parts = append(parts, part)
		}
	}
	return strings.Join(parts, "/"), isDir
}

func listing(entries []entry) string {
	out := "OK"
	for _, e := range entries {
		out += " " + e.line()
	}
	return out
}

func readZip(data []byte) (result []entry, failure error) {
	defer func() {
		if r := recover(); r != nil {
			failure = fmt.Errorf("panic: %v", r)
		}
	}()
	reader, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return nil, err
	}
	for _, file := range reader.File {
		name, isDir := cleaned(file.Name)
		var content []byte
		if !file.FileInfo().IsDir() && !isDir {
			handle, err := file.Open()
			if err != nil {
				return nil, err
			}
			content, err = io.ReadAll(io.LimitReader(handle, 1<<28))
			handle.Close()
			if err != nil {
				return nil, err
			}
		}
		if name == "" {
			continue
		}
		mode := file.Mode()
		item := entry{name: name, size: len(content), mode: int(mode.Perm()), nanos: file.Modified.UnixNano(), sum: digest(content)}
		switch {
		case isDir || mode.IsDir():
			item.kind, item.size, item.sum = "d", 0, digest(nil)
		case mode&os.ModeSymlink != 0:
			item.kind, item.target, item.size, item.sum = "l", string(content), 0, digest(nil)
		default:
			item.kind = "f"
		}
		result = append(result, item)
	}
	return result, nil
}

func readTar(data []byte) (result []entry, failure error) {
	defer func() {
		if r := recover(); r != nil {
			failure = fmt.Errorf("panic: %v", r)
		}
	}()
	reader := tar.NewReader(bytes.NewReader(data))
	files := map[string][]byte{}
	for {
		header, err := reader.Next()
		if err == io.EOF {
			return result, nil
		}
		if err != nil {
			return nil, err
		}
		content, err := io.ReadAll(io.LimitReader(reader, 1<<28))
		if err != nil {
			return nil, err
		}
		name, _ := cleaned(header.Name)
		item := entry{name: name, size: len(content), mode: int(header.Mode) & 4095, nanos: header.ModTime.UnixNano(), sum: digest(content)}
		switch header.Typeflag {
		case tar.TypeReg:
			item.kind = "f"
		case tar.TypeDir:
			item.kind, item.size, item.sum = "d", 0, digest(nil)
		case tar.TypeSymlink:
			item.kind, item.target, item.size, item.sum = "l", header.Linkname, 0, digest(nil)
		case tar.TypeLink:
			target, _ := cleaned(header.Linkname)
			earlier, found := files[target]
			if !found {
				earlier = nil
			}
			item.kind, item.size, item.sum = "f", len(earlier), digest(earlier)
			content = earlier
		default:
			continue
		}
		if name == "" {
			continue
		}
		if item.kind == "f" {
			files[name] = content
		}
		result = append(result, item)
	}
}

type spec struct {
	kind   string
	name   string
	data   []byte
	mode   int64
	time   time.Time
	target string
}

var words = []string{"a", "b", "src", "lib", "readme", "é", "日本", "x y", "a.b", "...", "-", "~tmp", "data", "Z", "q9", "café", "name with space"}

func word(r *rand.Rand) string { return words[r.Intn(len(words))] }

func content(r *rand.Rand, size int) []byte {
	out := make([]byte, size)
	if r.Intn(2) == 0 {
		for i := range out {
			out[i] = byte('a' + r.Intn(4))
		}
		return out
	}
	r.Read(out)
	return out
}

func specs(r *rand.Rand, forTar bool) []spec {
	count := 1 + r.Intn(7)
	seen := map[string]bool{}
	var out []spec
	for len(out) < count {
		depth := 1 + r.Intn(3)
		parts := []string{}
		for i := 0; i < depth; i++ {
			parts = append(parts, word(r))
		}
		name := strings.Join(parts, "/")
		if r.Intn(12) == 0 {
			name = strings.Repeat("longcomponent", 9) + "/" + name
		}
		blocked := false
		for existing := range seen {
			if strings.HasPrefix(existing, name+"/") || strings.HasPrefix(name, existing+"/") || existing == name {
				blocked = true
			}
		}
		if blocked {
			continue
		}
		seen[name] = true
		item := spec{name: name, mode: int64([]int{420, 384, 493, 511, 292, 0}[r.Intn(6)])}
		if forTar && r.Intn(8) == 0 {
			item.mode |= 2048
		}
		if forTar {
			item.time = time.Unix(int64(r.Intn(4000000000))-1000000000, int64(r.Intn(2))*int64(r.Intn(1000000000)))
		} else {
			item.time = time.Unix(315532800+int64(r.Intn(1800000000)), 0)
		}
		switch r.Intn(6) {
		case 0:
			item.kind = "d"
		case 1:
			item.kind = "l"
			item.target = word(r) + "/" + word(r)
			if r.Intn(3) == 0 {
				item.target = strings.Repeat("t", 120) + "/x"
			}
		default:
			item.kind = "f"
			sizes := []int{0, 1, 5, 100, 511, 512, 513, 2000}
			item.data = content(r, sizes[r.Intn(len(sizes))])
		}
		out = append(out, item)
	}
	return out
}

func writeZip(r *rand.Rand, items []spec) []byte {
	var buffer bytes.Buffer
	writer := zip.NewWriter(&buffer)
	for _, item := range items {
		header := &zip.FileHeader{Name: item.name, Method: zip.Deflate, Modified: item.time}
		if r.Intn(3) == 0 {
			header.Method = zip.Store
		}
		mode := os.FileMode(item.mode & 511)
		switch item.kind {
		case "d":
			header.Name += "/"
			mode |= os.ModeDir
		case "l":
			mode |= os.ModeSymlink
		}
		header.SetMode(mode)
		handle, err := writer.CreateHeader(header)
		if err != nil {
			panic(err)
		}
		if item.kind == "l" {
			handle.Write([]byte(item.target))
		} else {
			handle.Write(item.data)
		}
	}
	writer.Close()
	return buffer.Bytes()
}

func writeTar(r *rand.Rand, items []spec) []byte {
	var buffer bytes.Buffer
	writer := tar.NewWriter(&buffer)
	formats := []tar.Format{tar.FormatUSTAR, tar.FormatPAX, tar.FormatGNU}
	var firstFile string
	for _, item := range items {
		header := &tar.Header{Name: item.name, Mode: item.mode, ModTime: item.time, Format: formats[r.Intn(3)]}
		if header.Format == tar.FormatUSTAR {
			header.ModTime = item.time.Truncate(time.Second)
			if header.ModTime.Unix() < 0 {
				header.Format = tar.FormatPAX
			}
		}
		switch item.kind {
		case "d":
			header.Typeflag = tar.TypeDir
			header.Name += "/"
		case "l":
			header.Typeflag = tar.TypeSymlink
			header.Linkname = item.target
		default:
			header.Typeflag = tar.TypeReg
			header.Size = int64(len(item.data))
			if firstFile != "" && r.Intn(5) == 0 {
				header.Typeflag = tar.TypeLink
				header.Linkname = firstFile
				header.Size = 0
			}
		}
		if err := writer.WriteHeader(header); err != nil {
			header.Format = tar.FormatPAX
			if err := writer.WriteHeader(header); err != nil {
				panic(err)
			}
		}
		if header.Typeflag == tar.TypeReg {
			writer.Write(item.data)
			if firstFile == "" {
				firstFile = item.name
			}
		}
	}
	if r.Intn(10) != 0 {
		writer.Close()
	}
	return buffer.Bytes()
}

func mutate(r *rand.Rand, data []byte, kind string) []byte {
	out := append([]byte(nil), data...)
	if len(out) == 0 {
		return out
	}
	switch r.Intn(7) {
	case 0:
		for i := 0; i <= r.Intn(3); i++ {
			out[r.Intn(len(out))] ^= 1 << uint(r.Intn(8))
		}
	case 1:
		out = out[:r.Intn(len(out))]
	case 2:
		for i := 0; i <= r.Intn(4); i++ {
			out[r.Intn(len(out))] = byte(r.Intn(256))
		}
	case 3:
		start := r.Intn(len(out))
		end := start + 1 + r.Intn(40)
		if end > len(out) {
			end = len(out)
		}
		out = append(out[:start], out[end:]...)
	case 4:
		insert := make([]byte, 1+r.Intn(30))
		r.Read(insert)
		at := r.Intn(len(out))
		out = append(out[:at], append(insert, out[at:]...)...)
	default:
		positions := fieldPositions(out, kind)
		if len(positions) > 0 {
			at := positions[r.Intn(len(positions))]
			width := []int{1, 2, 4}[r.Intn(3)]
			for i := 0; i < width && at+i < len(out); i++ {
				if r.Intn(2) == 0 {
					out[at+i] = byte(r.Intn(256))
				} else {
					out[at+i] ^= byte(1 << uint(r.Intn(8)))
				}
			}
		} else {
			out[r.Intn(len(out))] ^= 0xff
		}
	}
	return out
}

func fieldPositions(data []byte, kind string) []int {
	var positions []int
	if kind == "tar" {
		for block := 0; block+512 <= len(data); block += 512 {
			for i := 0; i < 160; i++ {
				positions = append(positions, block+i)
			}
		}
		return positions
	}
	for _, signature := range []string{"PK\x03\x04", "PK\x01\x02", "PK\x05\x06", "PK\x06\x06", "PK\x06\x07"} {
		offset := 0
		for {
			found := bytes.Index(data[offset:], []byte(signature))
			if found < 0 {
				break
			}
			for i := 0; i < 50 && offset+found+i < len(data); i++ {
				positions = append(positions, offset+found+i)
			}
			offset += found + 1
		}
	}
	return positions
}

func corpus(path string, seed int64, count int) {
	r := rand.New(rand.NewSource(seed))
	file, err := os.Create(path)
	if err != nil {
		panic(err)
	}
	defer file.Close()
	emit := func(kind string, data []byte) {
		fmt.Fprintf(file, "%s %s\n", kind, hex.EncodeToString(data))
	}
	for _, kind := range []string{"zip", "tar"} {
		perBase := 40
		for made := 0; made < count; {
			var base []byte
			if kind == "zip" {
				base = writeZip(r, specs(r, false))
			} else {
				base = writeTar(r, specs(r, true))
			}
			emit(kind, base)
			made++
			for i := 0; i < perBase && made < count; i++ {
				emit(kind, mutate(r, base, kind))
				made++
			}
		}
	}
}

type allowance struct {
	pattern *regexp.Regexp
	row     string
}

var allowances = []allowance{
	{regexp.MustCompile(`inflate: (data after the end of the deflate stream|unexpected end of data)`), "§3 entry data is checked by std.compress (Go ignores trailing bytes, reads directories)"},
	{regexp.MustCompile(`the name (has a NUL byte|is absolute|has a backslash|has a \.\. component)`), "§9 names ../x, /abs, backslash"},
	{regexp.MustCompile(`is not UTF-8`), "§9 a name that is not UTF-8"},
	{regexp.MustCompile(`the local header names another file`), "§9 local header name differs"},
	{regexp.MustCompile(`hard link to`), "§9 tar hard link (dangling)"},
	{regexp.MustCompile(`sparse entries are not supported`), "§9 tar sparse"},
	{regexp.MustCompile(`multi-volume archives are not supported`), "§4 multi-volume"},
	{regexp.MustCompile(`its data overlaps entry`), "§3 overlapping entries"},
	{regexp.MustCompile(`encrypted entries are not supported`), "§3 encryption"},
	{regexp.MustCompile(`compression method \d+ is not supported`), "§3 methods"},
	{regexp.MustCompile(`multi-disk archives are not supported`), "§3 multi-disk"},
	{regexp.MustCompile(`the data is larger than the header says`), "§3 lying sizes"},
	{regexp.MustCompile(`a directory entry has data`), "§3 directory with data"},
	{regexp.MustCompile(`a symbolic link needs`), "§3 link target rule"},
	{regexp.MustCompile(`the data runs into the central directory`), "§3 data bounds"},
	{regexp.MustCompile(`entry ".*/": (CRC-32 does not match|the data is \d+ bytes)`), "§3 directory entry checked (Go skips it)"},
	{regexp.MustCompile(`bad central directory record|a central directory record runs past|central directory size or offset does not fit`), "§3 directory found by its stated size (Go retries with base 0)"},
	{regexp.MustCompile(`no local header at byte`), "§3 local header"},
	{regexp.MustCompile(`the central directory is too small for`), "§3 directory count"},
	{regexp.MustCompile(`bad zip64`), "§3 zip64"},
	{regexp.MustCompile(`bad pax|bad number|number too large|negative size`), "§4 header numbers and pax"},
	{regexp.MustCompile(`(zip|tar) .*is a .* archive`), "wrong function"},
}

func compare(corpusPath, resultPath string) {
	corpusLines := lines(corpusPath)
	resultLines := lines(resultPath)
	if len(corpusLines) != len(resultLines) {
		fmt.Printf("archive oracle: %d inputs but %d results\n", len(corpusLines), len(resultLines))
		os.Exit(1)
	}
	counts := map[string]int{}
	explained := map[string]int{}
	unexplained := map[string][]string{}
	for i, input := range corpusLines {
		parts := strings.SplitN(input, " ", 2)
		data, _ := hex.DecodeString(parts[1])
		var want []entry
		var failure error
		if parts[0] == "zip" {
			want, failure = readZip(data)
		} else {
			want, failure = readTar(data)
		}
		got := resultLines[i]
		counts[parts[0]]++
		switch {
		case strings.HasPrefix(got, "OK"):
			if failure != nil && parts[0] == "tar" && endMarkerExplains(data, got) {
				explained["tar §4 a zero block ends the archive; Go needs two"]++
			} else if failure != nil && parts[0] == "tar" && metaFieldsExplain(data, got) {
				explained["tar §4 unused header fields (owner numbers, numbers of pax and GNU headers, the padding) are not checked"]++
			} else if failure != nil && parts[0] == "zip" && descriptorExplains(data, got) {
				explained["zip §3 data descriptors are not read (Go checks them)"]++
			} else if failure != nil {
				unexplained[parts[0]+" zontan accepts, Go refuses: "+failure.Error()] = append(unexplained[parts[0]+" zontan accepts, Go refuses: "+failure.Error()], strconv.Itoa(i))
				counts[parts[0]+" accepted-only-by-zontan"]++
			} else if got != listing(want) {
				if parts[0] == "tar" && trailingSlashExplains(got, want) {
					explained["tar §4 a name ending in / is a directory whatever its type (Go keeps a file)"]++
					continue
				}
				if parts[0] == "zip" && defaultModeExplains(got, want) {
					explained["zip §3 a maker other than Unix: mode 420/493, no link (Go reads the attributes)"]++
					continue
				}
				if parts[0] == "zip" && signedTimesExplain(got, want) {
					explained["zip §9 0x5455 time is signed (Go reads it unsigned)"]++
					continue
				}
				key := parts[0] + " content differs"
				unexplained[key] = append(unexplained[key], strconv.Itoa(i))
			} else {
				counts[parts[0]+" accepted, same content"]++
			}
		case failure != nil:
			counts[parts[0]+" both refuse"]++
		default:
			reason := got
			matched := false
			for _, rule := range allowances {
				if rule.pattern.MatchString(reason) {
					explained[parts[0]+" "+rule.row]++
					matched = true
					break
				}
			}
			if !matched {
				key := parts[0] + " only Go accepts: " + regexp.MustCompile(`\d+`).ReplaceAllString(reason, "N")
				unexplained[key] = append(unexplained[key], strconv.Itoa(i))
			}
		}
	}
	keys := []string{}
	for key := range counts {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		fmt.Printf("  %-44s %d\n", key, counts[key])
	}
	keys = keys[:0]
	for key := range explained {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		fmt.Printf("  explained: %-34s %d\n", key, explained[key])
	}
	total := 0
	keys = keys[:0]
	for key := range unexplained {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	for _, key := range keys {
		total += len(unexplained[key])
		shown := unexplained[key]
		if len(shown) > 3 {
			shown = shown[:3]
		}
		fmt.Printf("UNEXPLAINED %d x %s (inputs %s)\n", len(unexplained[key]), key, strings.Join(shown, ","))
	}
	fmt.Printf("archive oracle (mutants vs Go): %d inputs, %d unexplained\n", len(corpusLines), total)
	if total > 0 {
		os.Exit(1)
	}
}

func signedTimesExplain(got string, want []entry) bool {
	fields := strings.Split(got, " ")[1:]
	if len(fields) != len(want) {
		return false
	}
	for i, field := range fields {
		parts := strings.Split(field, ",")
		nanos, _ := strconv.ParseInt(parts[4], 10, 64)
		wanted := want[i]
		wanted.nanos = nanos
		if wanted.line() != field {
			return false
		}
		goNanos := want[i].nanos
		if nanos != goNanos && !(goNanos >= 1<<31*1e9 && nanos == goNanos-(1<<32)*1e9) {
			return false
		}
	}
	return true
}

func endMarkerExplains(data []byte, got string) bool {
	zero := make([]byte, 512)
	for block := 0; (block+1)*512 <= len(data); block++ {
		if bytes.Equal(data[block*512:(block+1)*512], zero) {
			prefix, failure := readTar(data[:block*512])
			if failure == nil && listing(prefix) == got {
				return true
			}
		}
	}
	return false
}

func defaultModeExplains(got string, want []entry) bool {
	fields := strings.Split(got, " ")[1:]
	if len(fields) != len(want) {
		return false
	}
	for i, field := range fields {
		parts := strings.Split(field, ",")
		mode, _ := strconv.Atoi(parts[3])
		wanted := want[i]
		if mode == wanted.mode && wanted.line() == field {
			continue
		}
		if mode != 420 && mode != 493 {
			return false
		}
		size, _ := strconv.Atoi(parts[2])
		kindOnly := wanted
		kindOnly.mode = mode
		if kindOnly.line() == field {
			continue
		}
		linkAsFile := wanted.kind == "l" && parts[0] == "f" && size == len(wanted.target) && parts[6] == digest([]byte(wanted.target)) && parts[5] == "" && parts[1] == hex.EncodeToString([]byte(wanted.name))
		if !linkAsFile {
			return false
		}
	}
	return true
}

func trailingSlashExplains(got string, want []entry) bool {
	fields := strings.Split(got, " ")[1:]
	if len(fields) != len(want) {
		return false
	}
	for i, field := range fields {
		parts := strings.Split(field, ",")
		if parts[0] == "d" && want[i].kind == "f" {
			parts[0], parts[2], parts[6] = "f", strconv.Itoa(want[i].size), want[i].sum
			field = strings.Join(parts, ",")
		}
		if field != want[i].line() {
			return false
		}
	}
	return true
}

func descriptorExplains(data []byte, got string) bool {
	patched := append([]byte(nil), data...)
	offset := 0
	for {
		found := bytes.Index(patched[offset:], []byte("PK\x01\x02"))
		if found < 0 {
			break
		}
		if at := offset + found + 8; at < len(patched) {
			patched[at] &^= 8
		}
		offset += found + 1
	}
	entries, failure := readZip(patched)
	return failure == nil && sameEntries(got, entries)
}

func sameEntries(got string, want []entry) bool {
	return got == listing(want) || defaultModeExplains(got, want) || signedTimesExplain(got, want)
}

func metaFieldsExplain(data []byte, got string) bool {
	patched := append([]byte(nil), data...)
	for at := 0; at+512 <= len(patched); {
		header := patched[at : at+512]
		if bytes.Equal(header, make([]byte, 512)) {
			patched = patched[:at]
			break
		}
		size, err := strconv.ParseInt(strings.Trim(string(header[124:135]), "\x00 "), 8, 64)
		if err != nil || size < 0 {
			size = 0
		}
		if strings.ContainsRune("xgLK", rune(header[156])) {
			copy(header[100:124], "0000000\x000000000\x000000000\x00")
			copy(header[136:148], "00000000000\x00")
		}
		copy(header[108:124], "0000000\x000000000\x00")
		copy(header[500:512], make([]byte, 12))
		copy(header[148:156], "        ")
		sum := 0
		for _, b := range header {
			sum += int(b)
		}
		copy(header[148:156], fmt.Sprintf("%06o\x00 ", sum))
		at += 512 + int((size+511)/512*512)
	}
	entries, failure := readTar(patched)
	return failure == nil && listing(entries) == got
}

func lines(path string) []string {
	data, err := os.ReadFile(path)
	if err != nil {
		panic(err)
	}
	text := strings.TrimSuffix(string(data), "\n")
	if text == "" {
		return nil
	}
	return strings.Split(text, "\n")
}

func verify(dir string) {
	names, _ := filepath.Glob(filepath.Join(dir, "w_*.zip"))
	tars, _ := filepath.Glob(filepath.Join(dir, "w_*.tar"))
	failures := 0
	checked := 0
	for _, path := range append(names, tars...) {
		wantBytes, err := os.ReadFile(path + ".want")
		if err != nil {
			panic(err)
		}
		data, _ := os.ReadFile(path)
		var got []entry
		var failure error
		isZip := strings.HasSuffix(path, ".zip")
		if isZip {
			got, failure = readZip(data)
		} else {
			got, failure = readTar(data)
		}
		want := strings.TrimSpace(string(wantBytes))
		checked++
		if failure != nil || listing(got) != want {
			failures++
			if failures <= 5 {
				fmt.Printf("Go reads %s differently: %v\n  go   %.300s\n  want %.300s\n", path, failure, listing(got), want)
			}
			continue
		}
		var command *exec.Cmd
		if isZip {
			command = exec.Command("unzip", "-t", path)
		} else {
			command = exec.Command("tar", "-tvf", path)
		}
		if output, err := command.CombinedOutput(); err != nil {
			failures++
			if failures <= 5 {
				fmt.Printf("host tool refuses %s: %v\n%s\n", path, err, output)
			}
		}
	}
	fmt.Printf("archive oracle (zontan writes, Go and host tools read): %d archives, %d failures\n", checked, failures)
	if failures > 0 {
		os.Exit(1)
	}
}

func main() {
	switch os.Args[1] {
	case "corpus":
		seed, _ := strconv.ParseInt(os.Args[3], 10, 64)
		count, _ := strconv.Atoi(os.Args[4])
		corpus(os.Args[2], seed, count)
	case "compare":
		compare(os.Args[2], os.Args[3])
	case "show":
		index, _ := strconv.Atoi(os.Args[3])
		parts := strings.SplitN(lines(os.Args[2])[index], " ", 2)
		data, _ := hex.DecodeString(parts[1])
		var shown []entry
		var failure error
		if parts[0] == "zip" {
			shown, failure = readZip(data)
		} else {
			shown, failure = readTar(data)
		}
		fmt.Println(failure)
		for _, e := range shown {
			fmt.Println(e.line())
		}
	case "hostile-make":
		hostileMake(os.Args[2])
	case "hostile-check":
		hostileCheck(os.Args[2], os.Args[3])
	case "verify":
		verify(os.Args[2])
	}
}
