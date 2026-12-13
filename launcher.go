package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"unsafe"
)

func main() {
	k := syscall.NewLazyDLL("kernel32.dll")
	job, _, _ := k.NewProc("CreateJobObjectW").Call(0, 0)
	var limits [144]byte
	limits[17] = 32
	ok, _, _ := k.NewProc("SetInformationJobObject").Call(job, 9, uintptr(unsafe.Pointer(&limits)), 144)
	assigned, _, _ := k.NewProc("AssignProcessToJobObject").Call(job, ^uintptr(0))
	if ok == 0 || assigned == 0 {
		panic("Cannot establish process cleanup")
	}
	path, _ := os.Executable()
	os.Chdir(filepath.Dir(path))
	cmd := exec.Command("runtime\\python.exe", "studio.py")
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	if err := cmd.Run(); err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
}
