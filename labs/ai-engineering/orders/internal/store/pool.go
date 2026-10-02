// Package store stands in for a database pool. Ping dials the database over TCP,
// so the lab needs no driver, only something listening on DB_ADDR.
package store

import (
	"context"
	"fmt"
	"net"
)

type Pool struct {
	addr   string
	dialer net.Dialer
}

func New(addr string) *Pool { return &Pool{addr: addr} }

// Ping returns nil if the database accepts a TCP connection before ctx ends.
func (p *Pool) Ping(ctx context.Context) error {
	conn, err := p.dialer.DialContext(ctx, "tcp", p.addr)
	if err != nil {
		return fmt.Errorf("ping %s: %w", p.addr, err)
	}
	return conn.Close()
}
