//go:build !windows

package istemci

// bilinenKlasorAPI, Unix'te yoktur; XDG ayari kullanilir.
var bilinenKlasorAPI func(kok string) (string, error)
