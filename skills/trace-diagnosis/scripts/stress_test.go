// stress_test.go — 压测脚本模板（只用标准库）
//
// 只对你有权限压测的环境执行。
//
// 用法：
//   1. 复制到项目临时目录: cp <skill>/scripts/stress_test.go cmd/stress_tmp/main.go
//   2. 需要鉴权时: export STRESS_AUTH='<Authorization 头的值>'
//   3. 运行: go run ./cmd/stress_tmp/ -url http://<host>/<path> -mode ladder -steps 5,10,15 -requests /tmp/real_requests.json
//   4. 验证完删除: rm -rf cmd/stress_tmp

package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

var targetURL string

// isOK 判断业务是否成功，按目标服务的返回结构调整。
// 默认：HTTP 200，且 code / retCode 不存在或为 0。
func isOK(status int, body []byte) (bool, string) {
	if status != http.StatusOK {
		return false, fmt.Sprintf("status=%d", status)
	}
	var r map[string]interface{}
	if json.Unmarshal(body, &r) != nil {
		return true, ""
	}
	for _, k := range []string{"code", "retCode"} {
		if v, ok := r[k]; ok && fmt.Sprint(v) != "0" && fmt.Sprint(v) != "" {
			return false, fmt.Sprintf("%s=%v", k, v)
		}
	}
	return true, ""
}

// makeBody 构造请求体，默认原样发送提取到的参数；需要补字段时在这里加。
func makeBody(req map[string]interface{}) []byte {
	b, _ := json.Marshal(req)
	return b
}

// ============ 压测逻辑（一般无需修改） ============

type result struct {
	status  int
	latency time.Duration
	err     error
}

func worker(id int, wg *sync.WaitGroup, reqs []map[string]interface{},
	client *http.Client, auth string, timeout time.Duration,
	suc, fail *int64, latencies chan time.Duration, errs chan string) {
	defer wg.Done()
	for _, req := range reqs {
		body := makeBody(req)
		httpReq, err := http.NewRequest("POST", targetURL, bytes.NewBuffer(body))
		if err != nil {
			atomic.AddInt64(fail, 1)
			report(errs, fmt.Sprintf("worker%d NewRequest: %v", id, err))
			continue
		}
		httpReq.Header.Set("Content-Type", "application/json")
		if auth != "" {
			httpReq.Header.Set("Authorization", auth)
		}

		start := time.Now()
		resp, err := client.Do(httpReq)
		latencies <- time.Since(start)
		if err != nil {
			atomic.AddInt64(fail, 1)
			report(errs, fmt.Sprintf("worker%d Do: %v", id, err))
			continue
		}
		respBody, _ := io.ReadAll(resp.Body)
		resp.Body.Close()

		if ok, why := isOK(resp.StatusCode, respBody); ok {
			atomic.AddInt64(suc, 1)
		} else {
			atomic.AddInt64(fail, 1)
			report(errs, fmt.Sprintf("worker%d %s", id, why))
		}
	}
}

// report 不阻塞：明细只留前 100 条，多的丢掉。
func report(errs chan string, s string) {
	select {
	case errs <- s:
	default:
	}
}

func round(concurrency int, reqs []map[string]interface{}, timeout time.Duration) {
	auth := os.Getenv("STRESS_AUTH")
	client := &http.Client{
		Timeout: timeout,
		Transport: &http.Transport{
			MaxIdleConnsPerHost: 50,
			IdleConnTimeout:     30 * time.Second,
		},
	}

	var suc, fail int64
	latencies := make(chan time.Duration, len(reqs))
	errs := make(chan string, 100)
	var wg sync.WaitGroup

	// 分发任务到 concurrency 个 worker
	chunk := (len(reqs) + concurrency - 1) / concurrency
	start := time.Now()
	for i := 0; i < concurrency; i++ {
		lo := i * chunk
		hi := lo + chunk
		if hi > len(reqs) {
			hi = len(reqs)
		}
		if lo >= len(reqs) {
			break
		}
		wg.Add(1)
		go worker(i, &wg, reqs[lo:hi], client, auth, timeout, &suc, &fail, latencies, errs)
	}
	wg.Wait()
	total := time.Since(start)
	close(latencies)
	close(errs)

	fmt.Printf("\n========== 并发 %d, 请求 %d ==========\n", concurrency, len(reqs))
	fmt.Printf("总耗时: %v\n", total)
	fmt.Printf("成功: %d  失败: %d\n", suc, fail)

	var lats []time.Duration
	var sum time.Duration
	maxLat := time.Duration(0)
	for l := range latencies {
		lats = append(lats, l)
		sum += l
		if l > maxLat {
			maxLat = l
		}
	}
	if len(lats) > 0 {
		sort.Slice(lats, func(i, j int) bool { return lats[i] < lats[j] })
		n := len(lats)
		fmt.Printf("延迟: avg=%v  p50=%v  p90=%v  p99=%v  max=%v\n",
			sum/time.Duration(n), lats[n/2], lats[int(float64(n)*0.9)],
			lats[int(float64(n)*0.99)], maxLat)
	}

	if fail > 0 {
		fmt.Printf("失败明细 (最多5条):\n")
		n := 0
		for e := range errs {
			if n >= 5 {
				break
			}
			fmt.Printf("  - %s\n", e)
			n++
		}
	} else {
		fmt.Println("✅ 零失败")
	}

	qps := float64(suc) / total.Seconds()
	fmt.Printf("吞吐: %.1f req/s\n", qps)
}

func main() {
	flag.StringVar(&targetURL, "url", "", "目标地址，如 http://host:port/path")
	mode := flag.String("mode", "ladder", "ladder(阶梯) 或 single(单档)")
	stepsArg := flag.String("steps", "5,10,15", "ladder 模式的并发阶梯，从当前值起步")
	c := flag.Int("c", 10, "single 模式并发数")
	timeout := flag.Duration("timeout", 8*time.Second, "单次请求超时")
	file := flag.String("requests", "", "真实请求 JSON 文件（analyze_trace.py --extract-requests 的输出）")
	flag.Parse()

	if targetURL == "" || *file == "" {
		fmt.Fprintln(os.Stderr, "必须指定 -url 和 -requests <real_requests.json>")
		os.Exit(1)
	}
	raw, err := os.ReadFile(*file)
	if err != nil {
		fmt.Fprintln(os.Stderr, "read requests:", err)
		os.Exit(1)
	}
	var reqs []map[string]interface{}
	if err := json.Unmarshal(raw, &reqs); err != nil {
		fmt.Fprintln(os.Stderr, "unmarshal:", err)
		os.Exit(1)
	}
	if len(reqs) == 0 {
		fmt.Fprintln(os.Stderr, "请求文件是空的")
		os.Exit(1)
	}
	fmt.Printf("加载 %d 个真实请求\n", len(reqs))

	switch *mode {
	case "ladder":
		for _, s := range strings.Split(*stepsArg, ",") {
			n, err := strconv.Atoi(strings.TrimSpace(s))
			if err != nil || n < 1 {
				fmt.Fprintln(os.Stderr, "并发数不对:", s)
				os.Exit(1)
			}
			round(n, reqs, *timeout)
			time.Sleep(2 * time.Second)
		}
	case "single":
		round(*c, reqs, *timeout)
	default:
		fmt.Fprintln(os.Stderr, "unknown mode")
		os.Exit(1)
	}
}
