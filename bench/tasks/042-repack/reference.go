package main

import (
	"archive/tar"
	"archive/zip"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"sort"
	"strings"
)

type file struct {
	name string
	data []byte
}

func fail(code int, format string, args ...any) {
	fmt.Fprintf(os.Stderr, "error: "+format+"\n", args...)
	os.Exit(code)
}

type entry struct {
	name string
	file bool
	data []byte
}

func readZip(data []byte) ([]entry, error) {
	reader, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return nil, err
	}
	var found []entry
	for _, item := range reader.File {
		if item.FileInfo().IsDir() || item.Mode()&os.ModeSymlink != 0 {
			found = append(found, entry{name: item.Name})
			continue
		}
		opened, err := item.Open()
		if err != nil {
			return nil, err
		}
		content, err := io.ReadAll(opened)
		opened.Close()
		if err != nil {
			return nil, err
		}
		found = append(found, entry{item.Name, true, content})
	}
	return found, nil
}

func readTar(data []byte) ([]entry, error) {
	reader := tar.NewReader(bytes.NewReader(data))
	var found []entry
	for {
		header, err := reader.Next()
		if err == io.EOF {
			return found, nil
		}
		if err != nil {
			return nil, err
		}
		if header.Typeflag != tar.TypeReg {
			found = append(found, entry{name: header.Name})
			continue
		}
		content, err := io.ReadAll(reader)
		if err != nil {
			return nil, err
		}
		found = append(found, entry{header.Name, true, content})
	}
}

func readArchive(data []byte) ([]entry, error) {
	if len(data) == 0 {
		return nil, fmt.Errorf("the file is empty")
	}
	if len(data) > 1 && data[0] == 0x1f && data[1] == 0x8b {
		reader, err := gzip.NewReader(bytes.NewReader(data))
		if err != nil {
			return nil, err
		}
		inner, err := io.ReadAll(reader)
		if err != nil {
			return nil, err
		}
		return readTar(inner)
	}
	if found, err := readZip(data); err == nil {
		return found, nil
	}
	return readTar(data)
}

func isJunk(name string) bool {
	parts := strings.Split(name, "/")
	return strings.HasSuffix(name, ".tmp") || parts[len(parts)-1] == ".DS_Store" || strings.HasPrefix(name, "__MACOSX/")
}

func isUnsafe(name string) bool {
	if strings.HasPrefix(name, "/") {
		return true
	}
	for _, part := range strings.Split(name, "/") {
		if part == ".." {
			return true
		}
	}
	return false
}

func write(output string, files []file) error {
	var buffer bytes.Buffer
	switch {
	case strings.HasSuffix(output, ".zip"):
		writer := zip.NewWriter(&buffer)
		for _, item := range files {
			part, err := writer.Create(item.name)
			if err != nil {
				return err
			}
			if _, err := part.Write(item.data); err != nil {
				return err
			}
		}
		if err := writer.Close(); err != nil {
			return err
		}
	default:
		var sink io.Writer = &buffer
		var compressor *gzip.Writer
		if strings.HasSuffix(output, ".tar.gz") || strings.HasSuffix(output, ".tgz") {
			compressor = gzip.NewWriter(&buffer)
			sink = compressor
		}
		writer := tar.NewWriter(sink)
		for _, item := range files {
			if err := writer.WriteHeader(&tar.Header{Name: item.name, Mode: 0o644, Size: int64(len(item.data)), Typeflag: tar.TypeReg}); err != nil {
				return err
			}
			if _, err := writer.Write(item.data); err != nil {
				return err
			}
		}
		if err := writer.Close(); err != nil {
			return err
		}
		if compressor != nil {
			if err := compressor.Close(); err != nil {
				return err
			}
		}
	}
	return os.WriteFile(output, buffer.Bytes(), 0o644)
}

func main() {
	if len(os.Args) != 3 {
		fail(2, "usage: repack <input> <output>")
	}
	input, output := os.Args[1], os.Args[2]
	if !strings.HasSuffix(output, ".zip") && !strings.HasSuffix(output, ".tar") && !strings.HasSuffix(output, ".tar.gz") && !strings.HasSuffix(output, ".tgz") {
		fail(1, "%s: the name must end in .zip, .tar, .tar.gz or .tgz", output)
	}
	data, err := os.ReadFile(input)
	if err != nil {
		fail(1, "cannot read %s: %v", input, err)
	}
	entries, err := readArchive(data)
	if err != nil {
		fail(1, "%s: not a usable archive: %v", input, err)
	}
	kept := map[string][]byte{}
	for _, item := range entries {
		name := strings.TrimPrefix(item.name, "./")
		if name == "" {
			continue
		}
		if isUnsafe(name) {
			fail(1, "%s: unsafe entry name %q", input, name)
		}
		if item.file && !strings.HasSuffix(name, "/") && !isJunk(name) {
			kept[name] = item.data
		}
	}
	files := make([]file, 0, len(kept))
	for name, content := range kept {
		files = append(files, file{name, content})
	}
	sort.Slice(files, func(i, j int) bool { return files[i].name < files[j].name })
	if err := write(output, files); err != nil {
		fail(1, "cannot write %s: %v", output, err)
	}
	var listing strings.Builder
	for _, item := range files {
		sum := sha256.Sum256(item.data)
		fmt.Fprintf(&listing, "%d %s %s\n", len(item.data), hex.EncodeToString(sum[:]), item.name)
	}
	fmt.Print(listing.String())
}
