// Package lock provides a non-blocking exclusive OS file lock (flock).
//
// The lock is released by the kernel when the holding process exits, so a
// crashed orchestrator never leaves a stale lock. There is deliberately no
// time-based takeover: stealing the lock from a slow-but-alive process would
// let two dispatchers run at once.
package lock

import (
	"errors"
	"fmt"
	"os"
	"syscall"
)

// ErrBusy means another holder (process or open file description) has the lock.
var ErrBusy = errors.New("lock held by another orchestrator")

// Lock is a held flock on a file.
type Lock struct{ f *os.File }

// TryAcquire takes LOCK_EX|LOCK_NB on path. It returns ErrBusy when held.
func TryAcquire(path string) (*Lock, error) {
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o600)
	if err != nil {
		return nil, fmt.Errorf("open lock file: %w", err)
	}
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		f.Close()
		if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
			return nil, ErrBusy
		}
		return nil, fmt.Errorf("flock: %w", err)
	}
	// Informational only; never used for takeover decisions.
	_ = f.Truncate(0)
	_, _ = f.WriteAt([]byte(fmt.Sprintf("pid=%d\n", os.Getpid())), 0)
	return &Lock{f: f}, nil
}

// Release unlocks and closes the file. Safe to call on nil.
func (l *Lock) Release() error {
	if l == nil || l.f == nil {
		return nil
	}
	_ = syscall.Flock(int(l.f.Fd()), syscall.LOCK_UN)
	err := l.f.Close()
	l.f = nil
	return err
}
