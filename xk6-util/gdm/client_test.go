package gdm

import (
	"fmt"
	"gdm-bench/xk6-util/util/common"
	"github.com/stretchr/testify/assert"
	"strings"
	"testing"
)

func TestInsert(t *testing.T) {
	poolOption := common.PoolOption{
		Address:  "127.0.0.1:8100",
		Space:    "default",
		Username: "SYSDBA",
		Password: "SYSDBA",
	}

	csvOption := common.CsvOption{
		CsvPath:       "E:\\goPath\\src\\k6-plugin-master\\example\\person.csv",
		CsvDelimiter:  "|",
		CsvWithHeader: true,
	}
	outputOption := common.OutputOption{
		Output: "output.csv",
	}
	option := common.GraphOption{
		PoolOption:   poolOption,
		CsvOption:    csvOption,
		OutputOption: outputOption,
	}

	graph := NewNebulaGraph()
	graph.SetOption(&option)

	init, err := graph.Init()
	assert.Nil(t, err)

	session, err := init.GetSession()
	assert.Nil(t, err)

	//format := "CREATE (:person {id:\"%v\",firstName: \"%v\", lastName: \"%v\", gender: \"%v\", birthday: \"%v\", creationDate: \"%v\", locationIP: \"%v\", browserUsed: \"%v\"})"
	//format := " (:person {_PRIMARY_KEY:\"%v\",firstName: \"%v\", lastName: \"%v\", gender: \"%v\", birthday: \"%v\"})"
	format := " (:person {firstName: \"%v\", lastName: \"%v\", gender: \"%v\", birthday: \"%v\"})"
	size := 2
	sqls := make([]string, 0, size)
	for i := 0; i < size; i++ {
		data, err := session.GetData()
		if err != nil {
			assert.Nil(t, err)
		}
		sqls = append(sqls, fmt.Sprintf(format, data[1], data[2], data[3], data[4]))
	}
	execute, err := session.Execute("CREATE " + strings.Join(sqls, ","))
	assert.Nil(t, err)
	println(execute.GetRowSize())
}
