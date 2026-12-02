package main

import (
	"strings"
	"testing"
	"unicode/utf8"
)

func TestSplitText(t *testing.T) {
	s := strings.Repeat("ab\n", 1500) + strings.Repeat("é", 2500)
	chunks := splitText(s, 2000)
	for _, c := range chunks {
		if utf8.RuneCountInString(c) > 2000 || c == "" {
			t.Fatalf("bad chunk len %d", utf8.RuneCountInString(c))
		}
	}
	if got := strings.ReplaceAll(strings.Join(chunks, ""), "\n", ""); got != strings.ReplaceAll(s, "\n", "") {
		t.Fatal("content lost")
	}
	if len(splitText("hi", 2000)) != 1 {
		t.Fatal("short")
	}
}

func TestBatchFiles(t *testing.T) {
	var fs []dlFile
	for i := 0; i < 12; i++ {
		fs = append(fs, dlFile{data: make([]byte, 3<<20)})
	}
	for _, b := range batchFiles(fs) {
		n := 0
		for _, f := range b {
			n += len(f.data)
		}
		if n > maxUploadBytes || len(b) > maxFilesPerMsg {
			t.Fatal("batch over limit")
		}
	}
	if len(batchFiles(fs)) != 4 {
		t.Fatalf("want 4 batches, got %d", len(batchFiles(fs)))
	}
}
