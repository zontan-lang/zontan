package main

import (
	"archive/zip"
	"bytes"
	"encoding/binary"
	"fmt"
	"hash/crc32"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

type hostileCase struct {
	id      string
	file    string
	expect  string
	setup   func(dest, outside string)
	assert  func(dest, outside string) string
	archive []byte
	seconds int
}

func rawTar(entries ...[]string) []byte {
	var out bytes.Buffer
	for _, e := range entries {
		name, typeflag, link, body := e[0], e[1], e[2], e[3]
		header := make([]byte, 512)
		copy(header[0:100], name)
		copy(header[100:108], fmt.Sprintf("%07o\x00", 0o644))
		copy(header[108:116], "0000000\x00")
		copy(header[116:124], "0000000\x00")
		copy(header[124:136], fmt.Sprintf("%011o\x00", len(body)))
		copy(header[136:148], "00000000000\x00")
		header[156] = typeflag[0]
		copy(header[157:257], link)
		copy(header[257:265], "ustar\x0000")
		if len(e) > 4 {
			copy(header[100:108], fmt.Sprintf("%07o\x00", atoi(e[4])))
		}
		copy(header[148:156], "        ")
		sum := 0
		for _, b := range header {
			sum += int(b)
		}
		copy(header[148:156], fmt.Sprintf("%06o\x00 ", sum))
		out.Write(header)
		out.WriteString(body)
		out.Write(make([]byte, (512-len(body)%512)%512))
	}
	out.Write(make([]byte, 1024))
	return out.Bytes()
}

func atoi(text string) int {
	n := 0
	for _, c := range text {
		n = n*10 + int(c-'0')
	}
	return n
}

func zipOf(build func(w *zip.Writer)) []byte {
	var buffer bytes.Buffer
	writer := zip.NewWriter(&buffer)
	build(writer)
	writer.Close()
	return buffer.Bytes()
}

func zipFile(w *zip.Writer, name, body string) {
	handle, err := w.Create(name)
	if err != nil {
		panic(err)
	}
	handle.Write([]byte(body))
}

func zipLink(w *zip.Writer, name, target string) {
	header := &zip.FileHeader{Name: name, Method: zip.Store}
	header.SetMode(os.ModeSymlink | 0o777)
	handle, err := w.CreateHeader(header)
	if err != nil {
		panic(err)
	}
	handle.Write([]byte(target))
}

func zipRaw(entries []rawZipEntry) []byte {
	var out bytes.Buffer
	var directory bytes.Buffer
	for _, e := range entries {
		offset := out.Len()
		crc := crc32.ChecksumIEEE(e.body)
		local := make([]byte, 30)
		copy(local, "PK\x03\x04")
		binary.LittleEndian.PutUint16(local[4:], 20)
		binary.LittleEndian.PutUint32(local[14:], crc)
		binary.LittleEndian.PutUint32(local[18:], uint32(len(e.body)))
		binary.LittleEndian.PutUint32(local[22:], uint32(len(e.body)))
		binary.LittleEndian.PutUint16(local[26:], uint16(len(e.name)))
		out.Write(local)
		out.WriteString(e.name)
		out.Write(e.body)
		central := make([]byte, 46)
		copy(central, "PK\x01\x02")
		binary.LittleEndian.PutUint16(central[4:], 0x031e)
		binary.LittleEndian.PutUint16(central[6:], 20)
		binary.LittleEndian.PutUint32(central[16:], crc)
		claimed := uint32(len(e.body))
		if e.claimed != 0 {
			claimed = e.claimed
		}
		binary.LittleEndian.PutUint32(central[20:], claimed)
		binary.LittleEndian.PutUint32(central[24:], claimed)
		binary.LittleEndian.PutUint16(central[28:], uint16(len(e.name)))
		binary.LittleEndian.PutUint32(central[38:], 0o100644<<16)
		binary.LittleEndian.PutUint32(central[42:], uint32(offset))
		if e.offset >= 0 && e.offsetSet {
			binary.LittleEndian.PutUint32(central[42:], uint32(e.offset))
		}
		directory.Write(central)
		directory.WriteString(e.name)
	}
	start := out.Len()
	out.Write(directory.Bytes())
	end := make([]byte, 22)
	copy(end, "PK\x05\x06")
	binary.LittleEndian.PutUint16(end[8:], uint16(len(entries)))
	binary.LittleEndian.PutUint16(end[10:], uint16(len(entries)))
	binary.LittleEndian.PutUint32(end[12:], uint32(directory.Len()))
	binary.LittleEndian.PutUint32(end[16:], uint32(start))
	out.Write(end)
	return out.Bytes()
}

type rawZipEntry struct {
	name      string
	body      []byte
	claimed   uint32
	offset    int
	offsetSet bool
}

func link(target, path string) {
	os.MkdirAll(filepath.Dir(path), 0o755)
	if err := os.Symlink(target, path); err != nil {
		panic(err)
	}
}

func fileContent(path string) string {
	data, err := os.ReadFile(path)
	if err != nil {
		return "<" + err.Error() + ">"
	}
	return string(data)
}

func hostileCases() []hostileCase {
	deep := strings.Repeat("d/", deepLevels()) + "f"
	deepest := strings.Repeat("d/", 2000) + "f"
	long := strings.Repeat("n", 300)
	pax := func(record string) string {
		return fmt.Sprintf("%d %s\n", len(record)+len(fmt.Sprint(len(record)+3))+2, record)
	}
	cases := []hostileCase{
		{id: "zip-dotdot", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, "../x", "pwn") })},
		{id: "tar-dotdot", file: "tar", expect: "refuse", archive: rawTar([]string{"../x", "0", "", "pwn"})},
		{id: "zip-dotdot-middle", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, "a/../../x", "pwn") })},
		{id: "tar-dotdot-middle", file: "tar", expect: "refuse", archive: rawTar([]string{"a/../../x", "0", "", "pwn"})},
		{id: "zip-absolute", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, "/tmp/zt-hostile-absolute", "pwn") })},
		{id: "tar-absolute", file: "tar", expect: "refuse", archive: rawTar([]string{"/tmp/zt-hostile-absolute", "0", "", "pwn"})},
		{id: "zip-double-slash", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, "//tmp/zt-hostile-absolute", "pwn") })},
		{id: "zip-backslash", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, `a\..\x`, "pwn") })},
		{id: "tar-backslash-is-a-name", file: "tar", expect: "ok", archive: rawTar([]string{`a\..\x`, "0", "", "text"}),
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, `a\..\x`)) != "text" {
					return "the backslash name was not created inside dest"
				}
				return ""
			}},
		{id: "zip-drive-letter", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipFile(w, `C:\windows\x`, "pwn") })},
		{id: "zip-nul", file: "zip", expect: "refuse", archive: zipRaw([]rawZipEntry{{name: "a\x00../../x", body: []byte("pwn")}})},
		{id: "tar-nul-pax", file: "tar", expect: "refuse", archive: rawTar([]string{"PaxHeaders", "x", "", pax("path=a\x00b")}, []string{"x", "0", "", "pwn"})},
		{id: "zip-empty-name", file: "zip", expect: "ok", archive: zipOf(func(w *zip.Writer) { zipFile(w, "", "x"); zipFile(w, "ok", "fine") })},
		{id: "tar-dot-root", file: "tar", expect: "ok", archive: rawTar([]string{"./", "5", "", ""}, []string{"./f", "0", "", "fine"}),
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, "f")) != "fine" {
					return "./f missing"
				}
				return ""
			}},
		{id: "tar-link-then-write", file: "tar", expect: "refuse", archive: rawTar([]string{"l", "2", "../outside", ""}, []string{"l/pwn", "0", "", "pwn"})},
		{id: "zip-link-then-write", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipLink(w, "l", "../outside"); zipFile(w, "l/pwn", "pwn") })},
		{id: "tar-link-chain", file: "tar", expect: "refuse", archive: rawTar([]string{"sub/", "5", "", ""}, []string{"sub/b", "2", "..", ""}, []string{"a", "2", "sub/b/..", ""}, []string{"a/pwn", "0", "", "pwn"})},
		{id: "tar-absolute-link", file: "tar", expect: "refuse", archive: rawTar([]string{"l", "2", "/etc", ""}, []string{"l/pwn", "0", "", "pwn"})},
		{id: "zip-absolute-link", file: "zip", expect: "refuse", archive: zipOf(func(w *zip.Writer) { zipLink(w, "l", "/etc") })},
		{id: "tar-hardlink-outside", file: "tar", expect: "refuse", archive: rawTar([]string{"h", "1", "../outside/sentinel.txt", ""})},
		{id: "tar-hardlink-absolute", file: "tar", expect: "refuse", archive: rawTar([]string{"h", "1", "/etc/passwd", ""})},
		{id: "tar-hardlink-inside", file: "tar", expect: "ok", archive: rawTar([]string{"a", "0", "", "data"}, []string{"h", "1", "a", ""}),
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, "h")) != "data" {
					return "the hard link did not become a file with the content"
				}
				return ""
			}},
		{id: "tar-file-over-dir", file: "tar", expect: "refuse", archive: rawTar([]string{"d/", "5", "", ""}, []string{"d", "0", "", "x"})},
		{id: "tar-dir-over-file", file: "tar", expect: "refuse", archive: rawTar([]string{"d", "0", "", "x"}, []string{"d/", "5", "", ""})},
		{id: "tar-link-over-dir", file: "tar", expect: "refuse", archive: rawTar([]string{"d/", "5", "", ""}, []string{"d", "2", "x", ""})},
		{id: "tar-duplicates", file: "tar", expect: "ok", archive: rawTar([]string{"x", "0", "", "first"}, []string{"x", "0", "", "second"}),
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, "x")) != "second" {
					return "the later duplicate did not win"
				}
				return ""
			}},
		{id: "tar-case-names", file: "tar", expect: "ok", archive: rawTar([]string{"Readme", "0", "", "one"}, []string{"README", "0", "", "two"})},
		{id: "tar-setuid", file: "tar", expect: "ok", archive: rawTar([]string{"s", "0", "", "x", "2541"}),
			assert: func(dest, outside string) string {
				info, err := os.Lstat(filepath.Join(dest, "s"))
				if err != nil {
					return err.Error()
				}
				if info.Mode()&(os.ModeSetuid|os.ModeSetgid|os.ModeSticky) != 0 {
					return "setuid, setgid or sticky survived extraction"
				}
				return ""
			}},
		{id: "tar-devices-and-fifo", file: "tar", expect: "ok", archive: rawTar([]string{"null", "3", "", ""}, []string{"disk", "4", "", ""}, []string{"pipe", "6", "", ""}, []string{"f", "0", "", "kept"}),
			assert: func(dest, outside string) string {
				names, _ := os.ReadDir(dest)
				if len(names) != 1 || names[0].Name() != "f" {
					return "devices and fifos were not left out"
				}
				return ""
			}},
		{id: "zip-lying-size", file: "zip", expect: "refuse", archive: zipRaw([]rawZipEntry{{name: "x", body: bytes.Repeat([]byte("a"), 1000), claimed: 5}})},
		{id: "zip-huge-claim", file: "zip", expect: "refuse", archive: zipRaw([]rawZipEntry{{name: "x", body: []byte("abc"), claimed: 0xfffffff0}})},
		{id: "zip-overlap", file: "zip", expect: "refuse", archive: zipRaw([]rawZipEntry{{name: "a", body: []byte("data")}, {name: "a", body: []byte("data"), offset: 0, offsetSet: true}})},
		{id: "tar-pax-path-dotdot", file: "tar", expect: "refuse", archive: rawTar([]string{"PaxHeaders", "x", "", pax("path=../x")}, []string{"safe", "0", "", "pwn"})},
		{id: "tar-gnu-longname-dotdot", file: "tar", expect: "refuse", archive: rawTar([]string{"././@LongLink", "L", "", "../x\x00"}, []string{"safe", "0", "", "pwn"})},
		{id: "tar-pax-linkpath-escape", file: "tar", expect: "refuse", archive: rawTar([]string{"PaxHeaders", "x", "", pax("linkpath=../outside")}, []string{"l", "2", "", ""})},
		{id: "tar-long-component", file: "tar", expect: "refuse", archive: rawTar([]string{"PaxHeaders", "x", "", pax("path=" + long)}, []string{"x", "0", "", "x"})},
		{id: "tar-deep-names", file: "tar", expect: "any", archive: rawTar([]string{"PaxHeaders", "x", "", pax("path=" + deep)}, []string{"x", "0", "", "x"})},
		{id: "tar-deep-2000", file: "tar", expect: "ok", seconds: 20, archive: rawTar([]string{"PaxHeaders", "x", "", pax("path=" + deepest)}, []string{"x", "0", "", "x"})},
		{id: "tar-self-link", file: "tar", expect: "refuse", archive: rawTar([]string{"l", "2", "l", ""}, []string{"l/x", "0", "", "x"})},
		{id: "tar-link-then-replace", file: "tar", expect: "ok", archive: rawTar([]string{"victim", "0", "", "original"}, []string{"l", "2", "victim", ""}, []string{"l", "0", "", "replaced"}),
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, "victim")) != "original" {
					return "the file was written through the link"
				}
				return ""
			}},
		{id: "tar-existing-link-followed-out", file: "tar", expect: "refuse", archive: rawTar([]string{"l/pwn", "0", "", "pwn"}),
			setup: func(dest, outside string) { link("../outside", filepath.Join(dest, "l")) }},
		{id: "tar-existing-link-replaced", file: "tar", expect: "ok", archive: rawTar([]string{"l", "0", "", "replaced"}),
			setup: func(dest, outside string) { link("../outside/sentinel.txt", filepath.Join(dest, "l")) },
			assert: func(dest, outside string) string {
				if fileContent(filepath.Join(dest, "l")) != "replaced" {
					return "the existing link was not replaced"
				}
				return ""
			}},
	}
	return cases
}

func tree(root string) string {
	var lines []string
	filepath.Walk(root, func(path string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		relative, _ := filepath.Rel(root, path)
		entry := fmt.Sprintf("%s %o", relative, info.Mode())
		if info.Mode().IsRegular() {
			entry += " " + digest([]byte(fileContent(path)))
		}
		if info.Mode()&os.ModeSymlink != 0 {
			target, _ := os.Readlink(path)
			entry += " -> " + target
		}
		lines = append(lines, entry)
		return nil
	})
	sort.Strings(lines)
	return strings.Join(lines, "\n")
}

func hostileMake(dir string) {
	var index []string
	for _, c := range hostileCases() {
		work := filepath.Join(dir, c.id)
		dest := filepath.Join(work, "dest")
		outside := filepath.Join(work, "outside")
		os.MkdirAll(dest, 0o755)
		os.MkdirAll(outside, 0o755)
		os.WriteFile(filepath.Join(outside, "sentinel.txt"), []byte("sentinel"), 0o644)
		if c.setup != nil {
			c.setup(dest, outside)
		}
		archive := filepath.Join(dir, c.id+"."+c.file)
		os.WriteFile(archive, c.archive, 0o644)
		index = append(index, c.id+" "+archive+" "+dest)
	}
	os.WriteFile(filepath.Join(dir, "cases.txt"), []byte(strings.Join(index, "\n")+"\n"), 0o644)
}

func hostileCheck(dir, resultPath string) {
	verdicts := map[string]string{}
	millis := map[string]int{}
	for _, line := range lines(resultPath) {
		parts := strings.SplitN(line, " ", 3)
		verdicts[parts[0]] = parts[2]
		millis[parts[0]] = atoi(parts[1])
	}
	failures := 0
	refused, accepted := 0, 0
	for _, c := range hostileCases() {
		work := filepath.Join(dir, c.id)
		dest := filepath.Join(work, "dest")
		outside := filepath.Join(work, "outside")
		problems := []string{}
		verdict, ran := verdicts[c.id]
		if !ran {
			problems = append(problems, "no verdict")
		}
		if c.seconds > 0 && millis[c.id] > c.seconds*1000 {
			problems = append(problems, fmt.Sprintf("took %d ms, the bound is %d s", millis[c.id], c.seconds))
		}
		if strings.HasPrefix(verdict, "OK") {
			accepted++
			if c.expect == "refuse" {
				problems = append(problems, "expected a refusal, got OK")
			}
		} else {
			refused++
			if c.expect == "ok" {
				problems = append(problems, "expected OK, got "+verdict)
			}
		}
		wantTree := "sentinel.txt 644 " + digest([]byte("sentinel"))
		if got := strings.TrimPrefix(tree(outside), strings.SplitN(tree(outside), "\n", 2)[0]+"\n"); got != wantTree {
			problems = append(problems, "the sentinel tree changed: "+got)
		}
		entries, _ := os.ReadDir(work)
		names := []string{}
		for _, e := range entries {
			names = append(names, e.Name())
		}
		if strings.Join(names, ",") != "dest,outside" {
			problems = append(problems, "the parent holds "+strings.Join(names, ","))
		}
		if _, err := os.Stat("/tmp/zt-hostile-absolute"); err == nil {
			problems = append(problems, "an absolute name wrote /tmp/zt-hostile-absolute")
		}
		if c.assert != nil {
			if problem := c.assert(dest, outside); problem != "" {
				problems = append(problems, problem)
			}
		}
		if len(problems) > 0 {
			failures++
			fmt.Printf("hostile %s: %s\n", c.id, strings.Join(problems, "; "))
		}
	}
	fmt.Printf("archive oracle (hostile corpus): %d cases (%d refused, %d accepted), %d failures\n", len(hostileCases()), refused, accepted, failures)
	if failures > 0 {
		os.Exit(1)
	}
}

func deepLevels() int {
	if text := os.Getenv("HOSTILE_DEPTH"); text != "" {
		return atoi(text)
	}
	return 400
}
