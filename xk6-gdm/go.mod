module gdm-bench/xk6-gdm

go 1.24.0

replace gdm-bench/xk6-util => ../xk6-util

require (
	github.com/neo4j/neo4j-go-driver/v5 v5.28.0
	go.k6.io/k6 v0.53.0
	gdm-bench/xk6-util v0.0.0-00010101000000-000000000000
)
