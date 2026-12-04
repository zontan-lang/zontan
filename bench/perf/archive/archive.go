package main

import (
	"archive/tar"
	"archive/zip"
	"bytes"
	"compress/gzip"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

var runs = 5

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

type item struct {
	name   string
	info   fs.FileInfo
	target string
}

func gather(root string) []item {
	var items []item
	filepath.WalkDir(root, func(path string, d fs.DirEntry, err error) error {
		if err != nil || path == root {
			return err
		}
		info, err := os.Lstat(path)
		if err != nil {
			return err
		}
		name, _ := filepath.Rel(root, path)
		it := item{name: filepath.ToSlash(name), info: info}
		if info.Mode()&fs.ModeSymlink != 0 {
			it.target, _ = os.Readlink(path)
		} else if !info.Mode().IsRegular() && !info.IsDir() {
			return nil
		}
		items = append(items, it)
		return nil
	})
	sort.Slice(items, func(i, j int) bool { return items[i].name < items[j].name })
	return items
}

func createZip(root, out string) int64 {
	file, err := os.Create(out)
	if err != nil {
		fail(err)
	}
	writer := zip.NewWriter(file)
	for _, it := range gather(root) {
		header, _ := zip.FileInfoHeader(it.info)
		header.Name = it.name
		header.Method = zip.Deflate
		if it.info.IsDir() {
			header.Name += "/"
		}
		w, err := writer.CreateHeader(header)
		if err != nil {
			fail(err)
		}
		switch {
		case it.info.Mode()&fs.ModeSymlink != 0:
			w.Write([]byte(it.target))
		case it.info.Mode().IsRegular():
			data, err := os.ReadFile(filepath.Join(root, it.name))
			if err != nil {
				fail(err)
			}
			w.Write(data)
		}
	}
	writer.Close()
	file.Close()
	return size(out)
}

func writeTarTo(w io.Writer, root string) {
	writer := tar.NewWriter(w)
	for _, it := range gather(root) {
		header, _ := tar.FileInfoHeader(it.info, it.target)
		header.Name = it.name
		if it.info.IsDir() {
			header.Name += "/"
		}
		header.Uid, header.Gid, header.Uname, header.Gname = 0, 0, "", ""
		if err := writer.WriteHeader(header); err != nil {
			fail(err)
		}
		if it.info.Mode().IsRegular() {
			data, err := os.ReadFile(filepath.Join(root, it.name))
			if err != nil {
				fail(err)
			}
			writer.Write(data)
		}
	}
	writer.Close()
}

func createTar(root, out string, compressed bool) int64 {
	file, err := os.Create(out)
	if err != nil {
		fail(err)
	}
	if compressed {
		var buffer bytes.Buffer
		writeTarTo(&buffer, root)
		gz, _ := gzip.NewWriterLevel(file, 6)
		gz.Write(buffer.Bytes())
		gz.Close()
	} else {
		writeTarTo(file, root)
	}
	file.Close()
	return size(out)
}

func size(path string) int64 {
	info, err := os.Stat(path)
	if err != nil {
		fail(err)
	}
	return info.Size()
}

func listZip(path string) int64 {
	r, err := zip.OpenReader(path)
	if err != nil {
		fail(err)
	}
	defer r.Close()
	var total int64
	for _, f := range r.File {
		total += int64(f.UncompressedSize64) + int64(len(f.Name))
	}
	return total
}

func tarBytes(path string, compressed bool) []byte {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	if !compressed {
		return data
	}
	gz, err := gzip.NewReader(bytes.NewReader(data))
	if err != nil {
		fail(err)
	}
	out, err := io.ReadAll(gz)
	if err != nil {
		fail(err)
	}
	return out
}

func listTar(path string, compressed bool) int64 {
	var reader io.Reader
	if compressed {
		reader = bytes.NewReader(tarBytes(path, true))
	} else {
		file, err := os.Open(path)
		if err != nil {
			fail(err)
		}
		defer file.Close()
		reader = file
	}
	tr := tar.NewReader(reader)
	var total int64
	for {
		h, err := tr.Next()
		if err == io.EOF {
			return total
		}
		if err != nil {
			fail(err)
		}
		total += h.Size + int64(len(h.Name))
	}
}

func extractZip(path, dest string) int64 {
	r, err := zip.OpenReader(path)
	if err != nil {
		fail(err)
	}
	defer r.Close()
	os.MkdirAll(dest, 0o755)
	root, err := os.OpenRoot(dest)
	if err != nil {
		fail(err)
	}
	defer root.Close()
	var total int64
	for _, f := range r.File {
		name := strings.TrimSuffix(f.Name, "/")
		mode := f.Mode()
		switch {
		case f.FileInfo().IsDir():
			root.MkdirAll(name, 0o755)
		case mode&fs.ModeSymlink != 0:
			h, _ := f.Open()
			target, _ := io.ReadAll(h)
			h.Close()
			root.MkdirAll(filepath.Dir(name), 0o755)
			root.Remove(name)
			if err := root.Symlink(string(target), name); err != nil {
				fail(err)
			}
		default:
			root.MkdirAll(filepath.Dir(name), 0o755)
			out, err := root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, mode.Perm())
			if err != nil {
				fail(err)
			}
			h, _ := f.Open()
			n, _ := io.Copy(out, h)
			h.Close()
			out.Close()
			total += n
			root.Chtimes(name, f.Modified, f.Modified)
		}
	}
	return total
}

func extractTar(path, dest string, compressed bool) int64 {
	tr := tar.NewReader(bytes.NewReader(tarBytes(path, compressed)))
	os.MkdirAll(dest, 0o755)
	root, err := os.OpenRoot(dest)
	if err != nil {
		fail(err)
	}
	defer root.Close()
	var total int64
	for {
		h, err := tr.Next()
		if err == io.EOF {
			return total
		}
		if err != nil {
			fail(err)
		}
		name := strings.TrimSuffix(h.Name, "/")
		switch h.Typeflag {
		case tar.TypeDir:
			root.MkdirAll(name, 0o755)
		case tar.TypeSymlink:
			root.MkdirAll(filepath.Dir(name), 0o755)
			root.Remove(name)
			if err := root.Symlink(h.Linkname, name); err != nil {
				fail(err)
			}
		case tar.TypeReg:
			root.MkdirAll(filepath.Dir(name), 0o755)
			out, err := root.OpenFile(name, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, fs.FileMode(h.Mode&0o777))
			if err != nil {
				fail(err)
			}
			n, _ := io.Copy(out, tr)
			out.Close()
			total += n
			root.Chtimes(name, h.ModTime, h.ModTime)
		}
	}
}

func memoryRoundTripZip(path string) int64 {
	data, _ := os.ReadFile(path)
	r, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		fail(err)
	}
	var out bytes.Buffer
	w := zip.NewWriter(&out)
	for _, f := range r.File {
		h, _ := f.Open()
		content, _ := io.ReadAll(h)
		h.Close()
		header := f.FileHeader
		header.Method = zip.Deflate
		header.CompressedSize64, header.UncompressedSize64, header.CRC32 = 0, 0, 0
		o, err := w.CreateHeader(&header)
		if err != nil {
			fail(err)
		}
		o.Write(content)
	}
	w.Close()
	return int64(out.Len())
}

func memoryRoundTripTar(path string) int64 {
	tr := tar.NewReader(bytes.NewReader(tarBytes(path, false)))
	var out bytes.Buffer
	w := tar.NewWriter(&out)
	for {
		h, err := tr.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			fail(err)
		}
		content, _ := io.ReadAll(tr)
		w.WriteHeader(h)
		w.Write(content)
	}
	w.Close()
	return int64(out.Len())
}

func peakKilobytes() int {
	data, err := os.ReadFile("/proc/self/status")
	if err != nil {
		return 0
	}
	for _, line := range strings.Split(string(data), "\n") {
		if strings.HasPrefix(line, "VmHWM:") {
			n, _ := strconv.Atoi(strings.Fields(line)[1])
			return n
		}
	}
	return 0
}

func main() {
	if len(os.Args) != 5 {
		fail(fmt.Errorf("usage: archive <row> <tree> <work> <runs>"))
	}
	row, tree, work := os.Args[1], os.Args[2], os.Args[3]
	runs, _ = strconv.Atoi(os.Args[4])
	os.MkdirAll(work, 0o755)
	zipPath, tarPath, tgzPath := filepath.Join(work, "a.zip"), filepath.Join(work, "a.tar"), filepath.Join(work, "a.tgz")
	dest := filepath.Join(work, "out")
	var body func() int64
	switch row {
	case "create-zip":
		body = func() int64 { return createZip(tree, zipPath) }
	case "create-tar":
		body = func() int64 { return createTar(tree, tarPath, false) }
	case "create-tgz":
		body = func() int64 { return createTar(tree, tgzPath, true) }
	case "list-zip":
		body = func() int64 { return listZip(zipPath) }
	case "list-tar":
		body = func() int64 { return listTar(tarPath, false) }
	case "list-tgz":
		body = func() int64 { return listTar(tgzPath, true) }
	case "extract-zip":
		body = func() int64 { os.RemoveAll(dest); return extractZip(zipPath, dest) }
	case "extract-tar":
		body = func() int64 { os.RemoveAll(dest); return extractTar(tarPath, dest, false) }
	case "extract-tgz":
		body = func() int64 { os.RemoveAll(dest); return extractTar(tgzPath, dest, true) }
	case "memory-zip":
		body = func() int64 { return memoryRoundTripZip(zipPath) }
	case "memory-tar":
		body = func() int64 { return memoryRoundTripTar(tarPath) }
	default:
		fail(fmt.Errorf("unknown row %s", row))
	}
	var seconds []float64
	var result int64
	for i := 0; i < runs; i++ {
		started := time.Now()
		result = body()
		seconds = append(seconds, time.Since(started).Seconds())
	}
	sort.Float64s(seconds)
	fmt.Printf("%s\t%d\t%d\t%d\n", row, int64(seconds[len(seconds)/2]*1e6), result, peakKilobytes())
}
