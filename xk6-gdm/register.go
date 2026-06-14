package xk6_gdm

import (
	"gdm-bench/xk6-util/cypher"
	"gdm-bench/xk6-util/gdm"
	"gdm-bench/xk6-util/mysql"
	"gdm-bench/xk6-util/util/aggcsv"
	"go.k6.io/k6/js/modules"
	"go.k6.io/k6/output"
)

// Register the extension on module initialization, available to
// import from JS as "k6/x/cypher".
func init() {
	modules.Register("k6/x/cypher", cypher.NewCypherModule())
	modules.Register("k6/x/gdm", gdm.NewModule())
	modules.Register("k6/x/mysql", mysql.NewMysqlModule())
	output.RegisterExtension("aggcsv", func(p output.Params) (output.Output, error) {
		return aggcsv.New(p)
	})
}
