package main

import (
	"fmt"
	"github.com/neo4j/neo4j-go-driver/v5/neo4j"
	"strconv"
	"time"
)

func buildDbURI(addr string, httpPort int) string {
	return fmt.Sprintf("neo4j://%s:%s/", addr, strconv.Itoa(httpPort))
}

func main() {
	dbURI := buildDbURI("10.13.22.64", 8100)
	newDriver, err := neo4j.NewDriver(dbURI, neo4j.BasicAuth("SYSDBA", "SYSDBA", ""), func(config *neo4j.Config) {
		config.MaxTransactionRetryTime = 1 * time.Hour
		config.MaxConnectionPoolSize = 1000
	})
	if err != nil {
		panic(err)
	}
	session := newDriver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: "default"})
	result, err := session.Run("MATCH (n) RETURN COUNT(n);", nil)
	if err != nil {
		panic(err)
	}
	for result.Next() {
		fmt.Println(result.Record())
	}
}
