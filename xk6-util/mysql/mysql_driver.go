package mysql

import (
	"database/sql"
	"fmt"
	_ "github.com/go-sql-driver/mysql"
	"gorm.io/driver/mysql"
	"gorm.io/gorm"
)

func NewMysqlModule() *Mysql {
	return &Mysql{}
}

// Mysql is the k6 extension for a Mysql driver.
type Mysql struct{}

// MysqlDriver is the mysql driver wrapper.
type MysqlDriver struct {
	driver *gorm.DB
}

type MysqlConfig struct {
	Address string `js:"address"`
}

type ResultRecord struct {
	CaseName     string  `js:"CaseName"`
	CaseContent  string  `js:"CaseContent"`
	Checks       float64 `js:"Checks"`
	DataReceived int64   `js:"DataReceived"`
	DataSent     int64   `js:"DataSent"`
	IterAvg      float64 `js:"IterAvg"`
	IterMin      float64 `js:"IterMin"`
	IterMed      float64 `js:"IterMed"`
	IterMax      float64 `js:"IterMax"`
	P90          float64 `js:"P90"`
	P95          float64 `js:"P95"`
	IterOps      float64 `js:"IterOps"`
	IterCount    int64   `js:"IterCount"`
	Vus          int64   `js:"Vus"`
	VusMax       int64   `js:"VusMax"`
	DurationMs   float64 `js:"DurationMs"`
}

type Xk6Result struct {
	ID           int64   `gorm:"primary_key"` // 设置主键
	CaseName     string  // 用例名称
	CaseContent  string  // 用例内容
	Checks       float64 // 检查通过比例
	DataReceived int64   // B/s
	DataSent     int64   // B/s
	IterAvg      float64 // ms
	IterMin      float64 // ms
	IterMed      float64 // ms
	IterMax      float64 // ms
	P90          float64 // ms
	P95          float64 // ms
	IterOps      float64 // /s
	IterCount    int64
	Vus          int64
	VusMax       int64
	DurationMs   float64 // 用例执行总毫秒数
}

// XDriver represents the Driver constructor (i.e. `neo4.j.NewDriver()`) and
func (*Mysql) XDriver(cfg MysqlConfig) interface{} {
	fmt.Println("地址:", cfg.Address)
	db, err := sql.Open("mysql", cfg.Address)
	if err != nil {
		panic(fmt.Sprintf("Failed to connect to mysql: %s", cfg.Address))
	}
	defer db.Close()
	err = db.Ping()
	if err != nil {
		panic(fmt.Sprintf("Ping to mysql failed: %s", err))
	}

	_, err = db.Exec("CREATE DATABASE IF NOT EXISTS xk6;")
	if err != nil {
		panic(fmt.Sprintf("create database xk6 error: %s", err))
	}
	gormDb, err := gorm.Open(mysql.Open(cfg.Address+"xk6?parseTime=true"), &gorm.Config{})
	if err != nil {
		panic(err)
	}

	// 自动建立表结构
	err = gormDb.AutoMigrate(&Xk6Result{})
	if err != nil {
		panic(err)
	}
	return &MysqlDriver{driver: gormDb}
}

func (d *MysqlDriver) CreateResult(res ResultRecord) {
	// 将结果写入数据库
	record := &Xk6Result{
		CaseName:     res.CaseName,
		CaseContent:  res.CaseContent,
		Checks:       res.Checks,
		DataReceived: res.DataReceived,
		DataSent:     res.DataSent,
		IterAvg:      res.IterAvg,
		IterMin:      res.IterMin,
		IterMed:      res.IterMed,
		IterMax:      res.IterMax,
		P90:          res.P90,
		P95:          res.P95,
		IterOps:      res.IterOps,
		IterCount:    res.IterCount,
		Vus:          res.Vus,
		VusMax:       res.VusMax,
		DurationMs:   res.DurationMs,
	}
	fmt.Println("record:", record)
	d.driver.Create(record)
}
