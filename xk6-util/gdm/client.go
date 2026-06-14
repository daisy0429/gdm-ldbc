package gdm

import (
	"encoding/json"
	"fmt"
	common2 "gdm-bench/xk6-util/util/common"
	"github.com/neo4j/neo4j-go-driver/v5/neo4j"
	"log"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
)

const EnvRetryTimes = "NEBULA_RETRY_TIMES"
const EnvRetryIntervalUs = "NEBULA_RETRY_INTERVAL_US"
const EnvRetryTimeoutUs = "NEBULA_RETRY_TIMEOUT_US"

type (
	// GraphPool nebula connection pool
	GraphPool struct {
		DataCh      chan common2.Data
		OutputCh    chan []string
		initialized bool
		closed      bool
		mutex       sync.Mutex
		csvReader   common2.ICsvReader
		sessPool    neo4j.Driver
		clients     []common2.IGraphClient
		graphOption *common2.GraphOption
		logger      logger
	}

	// GraphClient a wrapper for nebula client, could read data from DataCh
	GraphClient struct {
		Pool   *GraphPool
		DataCh chan common2.Data
		logger logger
	}

	// Response a wrapper for nebula resultSet
	Response struct {
		neo4j.Result
		ResponseTime int32
	}

	csvReaderStrategy int

	output struct {
		timeStamp    int64
		nGQL         string
		latency      int64
		responseTime int32
		isSucceed    bool
		rows         int32
		errorMsg     string
		firstRecord  string
	}

	logger interface {
		Info(msg string)
		Warn(msg string)
		Debug(msg string)
		Error(msg string)
		Fatal(msg string)
	}
)

var _ common2.IGraphClient = &GraphClient{}
var _ common2.IGraphClientPool = &GraphPool{}

const (
	// AllInOne read csv sequentially
	AllInOne csvReaderStrategy = iota
	// Separate read csv concurrently
	Separate
)

func formatOutput(o *output) []string {
	return []string{
		strconv.FormatInt(o.timeStamp, 10),
		o.nGQL,
		strconv.Itoa(int(o.latency)),
		strconv.Itoa(int(o.responseTime)),
		strconv.FormatBool(o.isSucceed),
		strconv.Itoa(int(o.rows)),
		o.firstRecord,
		o.errorMsg,
	}
}

var outputHeader []string = []string{
	"timestamp",
	"nGQL",
	"latency",
	"responseTime",
	"isSucceed",
	"rows",
	"firstRecord",
	"errorMsg",
}

// NewNebulaGraph New for k6 initialization.
func NewNebulaGraph() *GraphPool {
	return &GraphPool{
		logger: DefaultLogger{},
	}
}

// Init initializes nebula pool with address and concurrent, by default the bufferSize is 20000
func (gp *GraphPool) Init() (common2.IGraphClientPool, error) {
	var (
		err error
	)
	gp.mutex.Lock()
	defer gp.mutex.Unlock()
	if gp.initialized {
		return gp, nil
	}

	if gp.closed {
		return nil, fmt.Errorf("pool has been closed")
	}
	gp.logger.Debug("initializing graph pool")
	switch gp.graphOption.PoolPolicy {
	case string(common2.ConnectionPool):
		err = gp.initConnectionPool()
	case string(common2.SessionPool):
		err = gp.initConnectionPool()
	default:
		return nil, fmt.Errorf("invalid pool policy: %s, need connection or session", gp.graphOption.PoolPolicy)
	}
	if err != nil {
		return nil, err
	}
	gp.initialized = true
	if gp.graphOption.Output != "" {
		channelBufferSize := gp.graphOption.OutputChannelSize
		gp.OutputCh = make(chan []string, channelBufferSize)
		writer := common2.NewCsvWriter(gp.graphOption.Output, ",", outputHeader, gp.OutputCh)
		if err := writer.WriteForever(); err != nil {
			return nil, err
		}
	}
	if gp.graphOption.CsvPath != "" {
		gp.csvReader = common2.NewCsvReader(
			gp.graphOption.CsvPath,
			gp.graphOption.CsvDelimiter,
			gp.graphOption.CsvWithHeader,
			gp.graphOption.CsvDataLimit,
		)
		gp.DataCh = make(chan common2.Data, gp.graphOption.CsvChannelSize)
		if err := gp.csvReader.ReadForever(gp.DataCh); err != nil {
			return nil, err
		}
	}
	return gp, nil
}

func (gp *GraphPool) initConnectionPool() error {
	gp.clients = make([]common2.IGraphClient, 0, gp.graphOption.MaxSize)
	pool, err := neo4j.NewDriver("bolt://"+gp.graphOption.Address, neo4j.BasicAuth(gp.graphOption.Username, gp.graphOption.Password, ""), func(config *neo4j.Config) {
		config.MaxConnectionPoolSize = gp.graphOption.MaxSize
	})
	if err != nil {
		return err
	}
	gp.sessPool = pool
	gp.logger = DefaultLogger{}

	return nil
}

func (gp *GraphPool) validate(address string) ([]string, error) {
	return nil, nil
	//var hosts []graph.HostAddress
	//addrs := strings.Split(address, ",")
	//if len(addrs) == 0 {
	//	return nil, fmt.Errorf("Invalid address: %s", address)
	//}
	//for _, addr := range addrs {
	//	hostAndPort := strings.Split(addr, ":")
	//	if len(hostAndPort) != 2 {
	//		return nil, fmt.Errorf("Invalid address: %s", addr)
	//	}
	//	port, err := strconv.Atoi(hostAndPort[1])
	//	if err != nil {
	//		return nil, err
	//	}
	//	hosts = append(hosts, graph.HostAddress{
	//		Host: hostAndPort[0],
	//		Port: port,
	//	})
	//}
	//return hosts, nil
}

// Deprecated ConfigCsvStrategy sets csv reader strategy
func (gp *GraphPool) ConfigCsvStrategy(strategy int) {
	return
}

// Close closes the nebula pool
func (gp *GraphPool) Close() error {
	gp.mutex.Lock()
	defer gp.mutex.Unlock()
	if !gp.initialized {
		return nil
	}
	for _, s := range gp.clients {
		if s != nil {
			s.Close()
		}
	}
	//if gp.sessPool != nil {
	//	//todo
	//	//gp.sessPool
	//}
	gp.closed = true

	return nil
}

// GetSession gets the session from pool
func (gp *GraphPool) GetSession() (common2.IGraphClient, error) {
	//pool := gp.sessPool.NewSession(neo4j.SessionConfig{})
	s := &GraphClient{Pool: gp, DataCh: gp.DataCh, logger: gp.logger}
	return s, nil
}

func (gp *GraphPool) SetOption(option *common2.GraphOption) error {
	if gp.graphOption != nil {
		return nil
	}
	gp.graphOption = common2.MakeDefaultOption(option)
	if err := common2.ValidateOption(gp.graphOption); err != nil {
		return err
	}
	bs, _ := json.Marshal(gp.graphOption)
	gp.logger.Warn(fmt.Sprintf("testing option: %s\n", bs))
	return nil
}

var atomic_primary_key atomic.Int64

func (gp *GraphPool) GetNextPk() int64 {
	// 用于并发批量写入时，获取唯一递增的主键
	return atomic_primary_key.Add(1)
}

func (gc *GraphClient) Open() error {
	// nebula-go no need to open
	return nil
}

func (gc *GraphClient) Close() error {
	gc.Pool.Close()
	return nil
}

// GetData get data from csv reader
func (gc *GraphClient) GetData() (common2.Data, error) {
	if gc.DataCh != nil && len(gc.DataCh) != 0 {
		if d, ok := <-gc.DataCh; ok {
			return d, nil
		}
	}
	return nil, fmt.Errorf("no Data at all")
}

func (gc *GraphClient) executeRetry(stmt string, params map[string]any) (neo4j.Result, error) {
	// retry only when execution error
	// if other errors, e.g. SemanticError, would return directly
	var (
		resp neo4j.Result
		err  error
	)
	start := time.Now()
	for i := 0; i < gc.Pool.graphOption.RetryTimes+1; i++ {
		session := gc.Pool.sessPool.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeWrite, DatabaseName: gc.Pool.graphOption.Space})
		defer func() {
			if err := session.Close(); err != nil {
				fmt.Println("RunCypher Error:", err)
				log.Fatal(fmt.Errorf("could not close session: %w", err))
			}
		}()

		resp, err = session.Run(stmt, params)
		if err != nil {
			return nil, fmt.Errorf("retry timeout----------------------------------")
		}
		if gc.Pool.graphOption.RetryIntervalUs != 0 &&
			time.Since(start).Microseconds() > int64(gc.Pool.graphOption.RetryTimeoutUs) {
			return resp, fmt.Errorf("retry timeout")
		}
		if err != nil {
			gc.logger.Warn(fmt.Sprintf("execute error: %s", err.Error()))
			continue
		}
		<-time.After(time.Duration(gc.Pool.graphOption.RetryIntervalUs) * time.Microsecond)
	}
	return resp, err
}

// Execute executes nebula query
func (gc *GraphClient) Execute(stmt string, params map[string]any) (common2.IGraphResponse, error) {
	stmt = common2.ProcessStmt(stmt)
	start := time.Now()
	var (
		o      *output
		result common2.IGraphResponse
	)
	resp, err := gc.executeRetry(stmt, params)
	if err != nil {
		// to summary the error, should validate the response is nil or not in js.
		o = &output{
			timeStamp:    start.Unix(),
			nGQL:         stmt,
			latency:      0,
			responseTime: 0,
			isSucceed:    false,
			rows:         0,
			errorMsg:     err.Error(),
			firstRecord:  "",
		}
		result = nil
	}
	if err != nil {
		o = &output{
			timeStamp:    start.Unix(),
			nGQL:         stmt,
			latency:      0,
			responseTime: 0,
			isSucceed:    false,
			rows:         0,
			errorMsg:     err.Error(),
			firstRecord:  "",
		}
		result = nil
	}
	//consume, err := resp.Consume()
	o = &output{
		timeStamp: start.Unix(),
		nGQL:      stmt,
		//latency:      consume.ResultAvailableAfter().Microseconds(),
		responseTime: int32(time.Since(start) / 1000),
		isSucceed:    true,
		//rows:         int32(consume.Counters().NodesCreated()),
		errorMsg:    "success",
		firstRecord: "",
	}
	result = &Response{Result: resp, ResponseTime: o.responseTime}
	if gc.Pool.OutputCh == nil {
		return result, nil
	}

	select {
	case gc.Pool.OutputCh <- formatOutput(o):
	// abandon if the output chan is full.
	default:

	}
	return result, nil
}

// GetResponseTime GetResponseTime
func (r *Response) GetResponseTime() int32 {
	return r.ResponseTime
}

// IsSucceed IsSucceed
func (r *Response) IsSucceed() bool {
	//if r.ResultSet == nil || r.ResultSet.GetErrorCode() != graph.ErrorCode_SUCCEEDED {
	//	return false
	//}
	return true
}

// GetLatency GetLatency
func (r *Response) GetLatency() int64 {
	//if r.ResultSet != nil {
	//	return r.ResultSet.GetLatency()
	//}
	return 0
}

// GetRowSize GetRowSize
func (r *Response) GetRowSize() int32 {
	//if r.ResultSet != nil {
	//	return int32(r.ResultSet.GetRowSize())
	//}
	return 0
}
