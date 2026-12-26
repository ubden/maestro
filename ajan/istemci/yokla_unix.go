//go:build !windows

package istemci

// platformReddi, Unix'te ek bir kod gerektirmez (ECONNREFUSED yeterli).
func platformReddi(error) bool { return false }
