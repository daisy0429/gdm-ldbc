// ============================================================
// xk6-cypher 核心模块：k6 Neo4j 驱动扩展的 Go 实现
// ============================================================
//
// 本文件是 k6 JS 测试脚本中 `import cypher from 'k6/x/cypher'` 的后端实现。
// 它封装了 Neo4j 的 Bolt 协议驱动，把 Go 方法暴露为 JS 可调用的 API。
//
// 关键概念速查：
//
// 【k6 扩展原理】
//   k6 使用 xk6 工具把 Go 代码"注册"到 k6 二进制中。
//   Go struct 上以大写 X 开头的方法（如 XDriver）会自动成为 JS 构造函数，
//   其他大写方法（如 RunCypher）会自动成为 JS 实例方法。
//   struct 字段上加 `js:"xxx"` 标签，JS 端就用 xxx 作为属性名访问。
//
// 【Neo4j 驱动核心概念】
//   Driver（驱动）→ Session（会话）→ Transaction（事务）→ Result（结果）
//   - Driver: 与数据库的长期连接池，整个测试共享一个
//   - Session: 从 Driver 获取的短期连接，用完必须 Close()
//   - Transaction: 在 Session 内开启的事务，保证一组操作的原子性
//   - Result: 查询返回的记录集，需调用 Collect() 消费
//
// 【本模块的 JS API 映射】
//   JS 调用                          →  Go 方法                   →  说明
//   cypher.Driver(cfg)               →  XDriver(cfg)              →  创建驱动（单例）
//   cypher.TxnDriver(cfg)            →  XTxnDriver(cfg)           →  创建驱动+预建事务池
//   driver.runCypher(cql)            →  RunCypher(cql)            →  写入查询，返回 bool
//   driver.runCypherParams(cql,p)    →  RunCypherParams(cql,p)    →  参数化写入查询
//   driver.runCypherAndCheckCount(cql)→ RunCypherAndCheckCount(cql)→ 读取查询，返回COUNT值
//   driver.runSingleCypher(cql)      →  RunSingleCypher(cql)      →  仅模拟延迟，不执行
//   driver.runCypherAsync(cql)       →  RunCypherAsync(cql)       →  异步批量写入
//   driver.getNextPk()               →  GetNextPk()               →  自增主键
//   driver.appendCypher()            →  AppendCypher()            →  内置批量追加
//   driver.appendCypherDone()        →  AppendCypherDone()        →  刷新剩余批次
// ============================================================

package cypher

import (
	"fmt"
	"log"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"github.com/neo4j/neo4j-go-driver/v5/neo4j"
)

// ---- 类型定义 ----

// Cypher 是 k6 扩展的"模块入口"结构体。
// k6 框架约定：模块需要提供一个零值即可用的 struct，其上以 X 开头的方法
// 会被识别为 JS 构造函数（new 调用或直接调用）。
// 在 JS 中：`import cypher from 'k6/x/cypher'` → cypher 就是这个 Cypher 实例。
type Cypher struct{}

// NewCypherModule 创建模块实例，由 k6 框架在加载 JS 模块时调用。
// 返回的 *Cypher 就是 JS 端的 `cypher` 对象。
func NewCypherModule() *Cypher {
	return &Cypher{}
}

// Driver 是 Neo4j 驱动的包装器，包含了所有与数据库交互所需的状态。
// 一个 Driver 实例对应一个与数据库的连接池，整个测试脚本共享同一个（单例）。
//
// 字段说明：
//
//	driver       — Neo4j 官方 Go 驱动实例，管理底层连接池
//	mill         — 模拟延迟的微秒数（RunSingleCypher 使用）
//	cyphersCache — 内置批量写入的缓存（AppendCypher 使用）
//	sessPools    — 预创建的 Session 池（XTxnDriver 使用）
//	txnPools     — 预创建的 Transaction 池（XTxnDriver 使用，channel 实现）

// chan: 管道/通道。Go 直接用 chan 天然解决并发数据安全。
type Driver struct {
	driver       neo4j.Driver
	mill         int
	cyphersCache *CyphersCache
	sessPools    []neo4j.Session
	txnPools     chan neo4j.Transaction
}

// RunCypherResult 是 RunCypherInSession 的返回值，包含原始结果和错误。
// `js` 标签让 JS 端可以通过 .result 和 .error 访问这两个字段。
type RunCypherResult struct {
	Result neo4j.Result `js:"result"`
	Error  error        `js:"error"`
}

// Config 是创建 Driver 时传入的配置参数。
// `js` 标签定义了 JS 端对应的属性名，例如 Go 的 HTTPPort → JS 的 httpPort。
//
// JS 端用法示例：
//
//	const cfg = { address: "127.0.0.1", httpPort: 7687, user: "neo4j", password: "123", dbName: "neo4j", mill: 1 }
//	cypher.Driver(cfg)
type Config struct {
	Protocol                string        `js:"protocol"`                // 连接协议，默认 "bolt"
	Address                 string        `js:"address"`                 // 服务器地址（IP 或主机名）
	User                    string        `js:"user"`                    // 用户名
	HTTPPort                int           `js:"httpPort"`                // 端口号（虽然叫 httpPort，实际用于 bolt 协议）
	Password                string        `js:"password"`                // 密码
	MaxTransactionRetryTime time.Duration `js:"maxTransactionRetryTime"` // 事务重试超时时间
	DataBaseName            string        `js:"dbName"`                  // 数据库名，默认 "neo4j"
	Mill                    int           `js:"mill"`                    // RunSingleCypher 的模拟延迟（微秒）
	BatchSize               int           `js:"batchSize"`               // AppendCypher 的批次大小
	MaxTransactionPoolSize  int           `js:"maxTransactionPoolSize"`  // XTxnDriver 预建的事务池大小
}

// ---- 全局变量 ----

// DbName 存储当前使用的数据库名，默认 "neo4j"（Neo4j 社区版只有一个数据库）。
// 在 XDriver/XTxnDriver 中会根据 Config 更新此值。
var DbName = "neo4j"

// driver 是全局唯一的 Driver 实例（单例模式）。
// 无论 XDriver 或 XTxnDriver 被调用多少次，只创建一次 Driver。
var driver *Driver

// ---- 构造函数 ----

// XDriver 是 JS 端的 `cypher.Driver(cfg)` 构造函数。
// "X" 前缀是 k6 的约定：X 开头的方法会被识别为 JS 构造函数。
//
// 工作流程：
//  1. 如果 driver 已存在，直接返回（单例）
//  2. 如果协议为空，默认使用 "bolt"
//  3. 用 protocol://address:port/ 格式拼出数据库 URI
//  4. 创建 Neo4j 驱动，设置连接池大小=1000
//  5. 初始化 Driver 实例（含 CyphersCache）
//  6. 保存到全局 driver 变量并返回
//
// JS 端：`const driver = cypher.Driver({ address: "127.0.0.1", httpPort: 7687, ... })`
// func (方法接收者。谁的方法) 方法名(参数) 返回值类型
func (*Cypher) XDriver(cfg Config) interface{} {
	if driver != nil {
		return driver
	}
	if cfg.Protocol == "" {
		cfg.Protocol = "bolt"
	}
	dbURI := buildDbURI(cfg.Protocol, cfg.Address, cfg.HTTPPort)
	newDriver, err := neo4j.NewDriver(dbURI, neo4j.BasicAuth(cfg.User, cfg.Password, ""), func(config *neo4j.Config) {
		config.MaxTransactionRetryTime = cfg.MaxTransactionRetryTime
		config.MaxConnectionPoolSize = 1000
	})

	if err != nil {
		fmt.Println(fmt.Errorf("failed to create driver for Neo4j: %w", err))
		panic(fmt.Errorf("failed to create driver for Neo4j: %w", err))
	}
	DbName = strings.TrimSpace(cfg.DataBaseName)
	driver = &Driver{driver: newDriver, mill: cfg.Mill, cyphersCache: &CyphersCache{
		batchSize: cfg.BatchSize,
		slice:     make([]string, 0, cfg.BatchSize),
		params:    make(map[string]any),
		lock:      sync.RWMutex{},
	}}
	return driver
}

// XTxnDriver 是 JS 端的 `cypher.TxnDriver(cfg)` 构造函数。
// 与 XDriver 的区别：XTxnDriver 会额外预创建一个事务池。
//
// 事务池的作用：
//
//	每次查询都要 "开 Session → 开事务 → 执行 → 关闭"，开销很大。
//	XTxnDriver 在初始化时就预先创建 N 个 Session + Transaction，
//	存入 sessPools 和 txnPools（一个 buffered channel）。
//	后续调用 RunTxnCypherWithPool() 时直接从池中取事务，用完归还，
//	避免了反复创建/销毁的开销，适合高频查询场景。
//
// JS 端：`const driver = cypher.TxnDriver({ ..., maxTransactionPoolSize: 50 })`
func (*Cypher) XTxnDriver(cfg Config) interface{} {
	if driver != nil {
		return driver
	}
	dbURI := buildDbURI(cfg.Protocol, cfg.Address, cfg.HTTPPort)
	newDriver, err := neo4j.NewDriver(dbURI, neo4j.BasicAuth(cfg.User, cfg.Password, ""), func(config *neo4j.Config) {
		config.MaxTransactionRetryTime = cfg.MaxTransactionRetryTime
		config.MaxConnectionPoolSize = 1000
	})

	if err != nil {
		fmt.Println(fmt.Errorf("failed to create driver for Neo4j: %w", err))
		panic(fmt.Errorf("failed to create driver for Neo4j: %w", err))
	}
	DbName = strings.TrimSpace(cfg.DataBaseName)
	driver = &Driver{driver: newDriver, mill: cfg.Mill, cyphersCache: &CyphersCache{
		batchSize: cfg.BatchSize,
		slice:     make([]string, 0, cfg.BatchSize),
		params:    make(map[string]any),
		lock:      sync.RWMutex{},
	},
		sessPools: make([]neo4j.Session, 0, cfg.MaxTransactionPoolSize),
		txnPools:  make(chan neo4j.Transaction, cfg.MaxTransactionPoolSize),
	}
	// 预创建事务池：循环创建 Session + Transaction，存入池中备用
	for i := 0; i < cfg.MaxTransactionPoolSize; i++ {
		newSession := newDriver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
		transaction, err := newSession.BeginTransaction()
		if err != nil {
			panic(err)
		}
		driver.sessPools = append(driver.sessPools, newSession)
		driver.txnPools <- transaction
	}
	return driver
}

// ---- Driver 实例方法 ----

// RunCypherInSession 执行一条 Cypher 查询，支持用 id 替换模板中的 %d 占位符。
// 返回原始的 neo4j.Result 和 error，JS 端可进一步处理结果。
//
// 特殊用法：
//
//	如果 id == "-1"，则不做替换（保留 %d 原样）；
//	否则把 Cypher 中所有 %d 替换为 id 的值。
//
// JS 端：`driver.runCypherInSession("CREATE (n:Person {id: %d})", "123")`
func (d *Driver) RunCypherInSession(cypher string, id string) RunCypherResult {
	if id != "-1" {
		cypher = strings.ReplaceAll(cypher, "%d", string(id))
	}
	runResult := RunCypherResult{}
	// 创建 WRITE 模式的 Session（用于创建/修改数据）
	session := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeWrite, DatabaseName: DbName})
	defer func() {
		if err := session.Close(); err != nil {
			fmt.Println("RunCypher Error:", err)
			log.Fatal(fmt.Errorf("could not close session: %w", err))
		}
	}()

	runResult.Result, runResult.Error = session.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}
	return runResult
}

// RunCypherAndCheckCount 执行一条 Cypher 查询，返回结果集中第一条记录的第一个值。
// 通常用于执行 COUNT 查询并获取数值，以便校验查询结果数量是否正确。
//
// 流程：开 READ Session → 执行查询 → Collect 所有记录 → 返回第一条的第一个值
//
// JS 端：`driver.runCypherAndCheckCount("MATCH (n) RETURN COUNT(n)")`
//
//	返回值可能是 97（表示有 97 个节点）
func (d *Driver) RunCypherAndCheckCount(cypher string) interface{} {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}
	// READ 模式的 Session，不修改数据，适合 COUNT 等只读查询
	session := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
	defer func() {
		if err := session.Close(); err != nil {
			fmt.Println("RunCypher Error:", err)
			log.Fatal(fmt.Errorf("could not close session: %w", err))
		}
	}()

	runResult.Result, runResult.Error = session.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	records, _ := runResult.Result.Collect()
	// records[0].Values[0] 就是 RETURN 后第一个表达式的值
	return records[0].Values[0]
}

// RunCypher 是最常用的写入查询方法。
// 执行一条 Cypher 语句，调用 Collect() 消费结果，返回 bool 表示成功与否。
//
// 流程：开 WRITE Session → 执行 → Collect → true/false
//
// 注意：如果 session.Run() 失败，会直接 log.Fatal 终止进程，不会返回 false。
//
//	只有 Collect() 失败时才返回 false。
//
// JS 端：`driver.runCypher("CREATE (n:Person {name: 'Alice'})")`
func (d *Driver) RunCypher(cypher string) bool {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}

	newSession := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeWrite, DatabaseName: DbName})
	defer func() {
		if err := newSession.Close(); err != nil {
			fmt.Println("RunCypher Error:", err)
			log.Fatal(fmt.Errorf("could not close session: %w", err))
		}
	}()

	runResult.Result, runResult.Error = newSession.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	_, err := runResult.Result.Collect()
	if err != nil {
		return false
	}
	return true
}

// RunSingleCypher 不执行真正的查询，仅模拟一次延迟。
// 延迟时长由 Driver.mill 控制（单位：微秒）。
//
// 作用：在只想测试"有延迟"条件下的吞吐量时使用，不关心实际查询结果。
// 原理：开一个 READ Session，sleep(mill 微秒)，然后返回 true。
//
// JS 端：`driver.runSingleCypher("任意字符串")` → 永远返回 true
func (d *Driver) RunSingleCypher(cypher string) bool {
	session := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
	defer func() {
		if err := session.Close(); err != nil {
			fmt.Println("RunCypher Error:", err)
			log.Fatal(fmt.Errorf("could not close session: %w", err))
		}
	}()

	time.Sleep(time.Duration(d.mill) * time.Microsecond)
	return true
}

// GetReadSession 创建一个 READ 模式的 Session，返回给 JS 端使用。
// 调用者需要自行关闭这个 Session（JS 端无法调用 Close，所以可能存在泄漏风险）。
//
// 配合 RunFixCypher 使用：先用 GetReadSession 获取 Session，
// 然后多次调用 RunFixCypher(session, cql) 在同一 Session 上执行多条查询。
//
// JS 端：`const session = driver.getReadSession()`
func (d *Driver) GetReadSession() neo4j.Session {
	return d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
}

// RunFixCypher 在一个外部提供的 Session 上执行 Cypher 查询。
// "Fix" 指的是 Session 是固定的（由调用者提供），不是方法内部新建的。
// 适合在同一 Session 上连续执行多条查询的场景，避免反复创建/销毁 Session。
//
// JS 端：`driver.runFixCypher(session, "MATCH (n) RETURN n")`
func (d *Driver) RunFixCypher(session neo4j.Session, cypher string) bool {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}
	runResult.Result, runResult.Error = session.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	_, err := runResult.Result.Collect()
	if err != nil {
		return false
	}
	return true
}

// BeginTxn 创建一个 READ Session 并开启一个事务，返回事务对象。
// 调用者可在该事务上执行多条查询，保证它们在同一事务中。
//
// 注意：此方法创建了 Session 但没有保存引用，调用者无法关闭底层 Session，
// 可能存在 Session 泄漏问题。
//
// JS 端：`const txn = driver.beginTxn()`
func (d *Driver) BeginTxn() neo4j.Transaction {
	session := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
	transaction, err := session.BeginTransaction()
	if err != nil {
		return nil
	}
	return transaction
}

// RunTxnCypher 在一个外部提供的 Transaction 上执行 Cypher 查询。
// 与 RunFixCypher 类似，但操作的是事务级别而非 Session 级别。
//
// JS 端：`driver.runTxnCypher(txn, "MATCH (n) RETURN n")`
func (d *Driver) RunTxnCypher(txn neo4j.Transaction, cypher string) bool {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}
	runResult.Result, runResult.Error = txn.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	_, err := runResult.Result.Collect()
	if err != nil {
		return false
	}
	return true
}

// RunTxnCypherWithPool 从预创建的事务池中取出一个事务，执行查询后归还。
// 只在用 XTxnDriver 创建 Driver 时有效（txnPools 有内容）。
//
// 流程：从 channel 取事务 → 执行查询 → 归还到 channel
// 优点：避免了每次查询都要创建/销毁事务的开销。
//
// JS 端：`driver.runTxnCypherWithPool("MATCH (n) RETURN n")`
func (d *Driver) RunTxnCypherWithPool(cypher string) bool {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}
	// 从 buffered channel 中取出一个预创建的事务
	txn := <-d.txnPools
	defer func() {
		// 用完后归还到池中，供下次使用
		d.txnPools <- txn
	}()
	runResult.Result, runResult.Error = txn.Run(cypher, map[string]interface{}{})
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	_, err := runResult.Result.Collect()
	if err != nil {
		return false
	}
	return true
}

// CloseAllTxn 关闭所有预创建的事务和 Session。
// 通常在测试结束时调用，清理资源。
//
// 流程：
//  1. 从 txnPools channel 中逐个取出事务，执行 Rollback() 回滚
//  2. 关闭所有 sessPools 中的 Session
//
// JS 端：`driver.closeAllTxn()`
func (d *Driver) CloseAllTxn() {
	fmt.Println("关闭所有transaction")
	for i := 0; i < len(d.txnPools); i++ {
		txn := <-d.txnPools
		if txn == nil {
			break
		}
		err := txn.Rollback()
		if err != nil {
			panic(err)
		}
	}
	fmt.Println("关闭所有Session")
	for _, sess := range d.sessPools {
		err := sess.Close()
		if err != nil {
			panic(err)
		}
	}
}

// ---- 辅助函数 ----

// buildDbURI 根据 protocol、address、port 拼出数据库连接 URI。
// 例如：bolt://127.0.0.1:7687/
func buildDbURI(protocol string, addr string, httpPort int) string {
	return fmt.Sprintf("%s://%s:%s/", protocol, addr, strconv.Itoa(httpPort))
}

// ---- 异步批量写入 ----

// createCh 是异步写入的缓冲队列，容量 100000 条 Cypher 语句。
// RunCypherAsync 把语句写入此 channel，后台 goroutine 从 channel 读取并批量执行。
var createCh = make(chan string, 100000)

// onceCreateOnce 确保后台 goroutine 只启动一次（无论 RunCypherAsync 被调用多少次）。
var onceCreateOnce sync.Once

// wg 用于等待后台 goroutine 完成（但当前代码中 wg.Wait() 在 goroutine 还在运行时调用，可能有问题）。
var wg sync.WaitGroup

// RunCypherAsync 是异步批量写入方法。
// 把 Cypher 语句放入 channel，立即返回 true，不等待执行完成。
//
// 工作原理：
//  1. 第一次调用时，通过 sync.Once 启动一个后台 goroutine
//  2. goroutine 持续从 createCh 读取语句
//  3. 攒够 batchSize(10) 条后，拼接成一条大查询执行
//  4. 语句放入 channel 后立即返回，JS 端无需等待
//
// 注意：batchSize 硬编码为 10，且 goroutine 中使用的是 READ 模式 Session，
//
//	这与写入操作（CREATE）的逻辑不太一致，可能是遗留问题。
//
// JS 端：`driver.runCypherAsync("CREATE (n:Person {name: 'A'})")`
func (d *Driver) RunCypherAsync(cypher string) bool {
	onceCreateOnce.Do(func() {
		// 启动后台 goroutine：持续从 channel 读取，攒够一批后执行
		go func() {
			wg.Add(1)
			newSession := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeRead, DatabaseName: DbName})
			defer func() {
				if err := newSession.Close(); err != nil {
					fmt.Println("RunCypher Error:", err)
					log.Fatal(fmt.Errorf("could not close session: %w", err))
				}
			}()
			batchSize := 10
			batchString := make([]string, 0, batchSize)

			for {
				select {
				case cStr, ok := <-createCh:
					if !ok {
						// channel 已关闭，处理剩余数据后退出
						if len(cStr) == 0 {
							batchString = append(batchString, cStr)
							runResult := RunCypherResult{}
							cql := strings.Join(batchString, "")
							runResult.Result, runResult.Error = newSession.Run(cql, map[string]interface{}{})
							if runResult.Error != nil {
								fmt.Println("RunCypher Error:", runResult.Error)
								log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
							}

							_, err := runResult.Result.Collect()
							if err != nil {
								return
							}
							wg.Done()
						}
						return
					}

					// 攒够 batchSize 条时，拼接执行并清空缓存
					if len(batchString) == batchSize {
						cql := strings.Join(batchString, " ")
						runResult := RunCypherResult{}
						fmt.Println(cql)
						runResult.Result, runResult.Error = newSession.Run(cql, map[string]interface{}{})
						if runResult.Error != nil {
							fmt.Println("RunCypher Error:", runResult.Error)
							log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
						}

						_, err := runResult.Result.Collect()
						if err != nil {
							return
						}
						batchString = make([]string, 0, batchSize)
					}
				}
			}
		}()
		wg.Wait()
	})

	createCh <- cypher

	return true
}

// RunCypherParams 是参数化写入查询方法。
// 与 RunCypher 的区别：可以传入参数字典，避免字符串拼接，利用查询计划缓存。
//
// 参数化查询的优势：
//   - 查询模板结构固定（$pk, $name 等），数据库只需编译一次执行计划
//   - 后续调用只需换参数值，无需重新解析 Cypher，性能更好
//   - 避免 Cypher 注入风险
//
// JS 端：`driver.runCypherParams("CREATE (n:Person {id: $pk})", {pk: "123"})`
func (d *Driver) RunCypherParams(cypher string, params map[string]any) bool {
	cypher = strings.TrimSpace(cypher)
	runResult := RunCypherResult{}

	newSession := d.driver.NewSession(neo4j.SessionConfig{AccessMode: neo4j.AccessModeWrite, DatabaseName: DbName})
	defer func() {
		if err := newSession.Close(); err != nil {
			fmt.Println("RunCypher Error:", err)
			log.Fatal(fmt.Errorf("could not close session: %w", err))
		}
	}()

	// 与 RunCypher 的区别：session.Run 的第二个参数传入了 params
	runResult.Result, runResult.Error = newSession.Run(cypher, params)
	if runResult.Error != nil {
		fmt.Println("RunCypher Error:", runResult.Error)
		log.Fatal(fmt.Errorf("could not close session: %w", runResult.Error))
	}

	_, err := runResult.Result.Collect()
	if err != nil {
		return false
	}
	return true
}

// ---- 自增主键 ----

// atomic_primary_key 是线程安全的自增主键计数器，初始值为 0。
// 使用 atomic.Int64 保证多个 VU（虚拟用户）并发调用时不会重复。
var atomic_primary_key atomic.Int64

// GetNextPk 返回下一个自增主键值（从 1 开始递增）。
// 每次调用原子地加 1 并返回新值，线程安全。
//
// JS 端：`driver.getNextPk()` → 1, 2, 3, ...
func (d *Driver) GetNextPk() int64 {
	return atomic_primary_key.Add(1)
}

// ---- 内置批量写入（CyphersCache）----

// CyphersCache 是内置批量写入的缓存结构。
// AppendCypher() 每次追加一条语句到缓存，攒够 batchSize 后自动调用 RunCypherParams 发送。
//
// 字段说明：
//
//	batchSize — 一批攒多少条后自动发送
//	slice     — 缓存的 Cypher 语句列表
//	params    — 参数字典（所有语句的参数合并在一起）
//	lock      — 读写锁，保证多 VU 并发追加时线程安全
type CyphersCache struct {
	batchSize int
	slice     []string
	params    map[string]any
	lock      sync.RWMutex
}

// AppendCypher 是内置批量追加方法。
// 往 cyphersCache 中追加一条固定模板的 CREATE (:Person) 语句及其参数。
// 当缓存达到 batchSize 时，自动拼接并发送，然后清空缓存。
//
// 注意：此方法硬编码了 Person 节点的模板（_PRIMARY_KEY, name, age），
// 不支持自定义 Cypher 语句。如需自定义，请使用 RunCypherParams。
//
// 参数名使用下标编号（pk0, pk1, pk2...），保证同一批次内模板结构一致，
// 让数据库可以复用查询计划缓存。
//
// JS 端：`driver.appendCypher()`
func (d *Driver) AppendCypher() {
	d.cyphersCache.lock.Lock()
	defer d.cyphersCache.lock.Unlock()

	index := len(d.cyphersCache.slice)
	nextPk := d.GetNextPk()
	// 用下标编号参数名，保证同一批次模板结构相同
	p1 := fmt.Sprintf("pk%d", index)
	p2 := fmt.Sprintf("name%d", index)
	p3 := fmt.Sprintf("age%d", index)

	cypher := fmt.Sprintf("CREATE (:Person {_PRIMARY_KEY: $%s,name: $%s, age: $%s})", p1, p2, p3)
	d.cyphersCache.slice = append(d.cyphersCache.slice, cypher)
	d.cyphersCache.params[p1] = fmt.Sprintf("%d", nextPk)
	d.cyphersCache.params[p2] = fmt.Sprintf("new%d", nextPk)
	d.cyphersCache.params[p3] = nextPk

	// 达到批次大小时，拼接所有语句为一条，用参数化方式发送
	if len(d.cyphersCache.slice) == d.cyphersCache.batchSize {
		cql := strings.Join(d.cyphersCache.slice, " ")
		d.RunCypherParams(cql, d.cyphersCache.params)
		// 清空缓存，开始攒下一批
		d.cyphersCache.slice = make([]string, 0, d.cyphersCache.batchSize)
		d.cyphersCache.params = make(map[string]any)
	}
}

// AppendCypherDone 刷新缓存中不足一批的剩余语句。
// 通常在测试结束时（k6 teardown 阶段）调用，防止数据丢失。
//
// JS 端：`driver.appendCypherDone()`
func (d *Driver) AppendCypherDone() {
	d.cyphersCache.lock.Lock()
	defer d.cyphersCache.lock.Unlock()
	if len(d.cyphersCache.slice) > 0 {
		cql := strings.Join(d.cyphersCache.slice, " ")
		d.RunCypherParams(cql, d.cyphersCache.params)
		d.cyphersCache.slice = make([]string, 0, d.cyphersCache.batchSize)
		d.cyphersCache.params = make(map[string]any)
	}
}
