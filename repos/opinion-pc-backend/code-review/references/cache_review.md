# 缓存审查子 Skill

> 📌 **[SUB-SKILL LOADED: cache_review]** - 已加载缓存审查规则

## 项目背景
- Redis 配置: `conf/app.ini` [interfaceCache] 和 [keywordMapCache] 节
- Redis 客户端: `pkg/gredis/redis.go` (go-redis/redis v8)
- 全局实例: `gredis.InterfaceRedisClient`
- Key 前缀: `setting.InterfaceCacheSetting.KeyPrefix` / `ModelKeyPrefix`
- 使用场景: 接口缓存、Model 层缓存、关键词映射缓存

## gredis 函数签名

```go
// Set 设置缓存
func Set(c *gin.Context, conn *redis.Client, key string, data interface{}, t time.Duration, ext string) error

// Get 获取缓存
func Get(c *gin.Context, conn *redis.Client, key string, ext string) ([]byte, error)

// Delete 删除缓存
func Delete(c *gin.Context, conn *redis.Client, key string, ext string) (bool, error)
```

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| 缓存穿透 | 只缓存有数据的结果 | 空结果也缓存（短过期）`gredis.Set(c, conn, key, "[]", 1*time.Minute, "")` |
| 永久缓存 | `gredis.Set(c, conn, key, val, 0, "")` | `gredis.Set(c, conn, key, val, 10*time.Minute, "")` |
| Key 无前缀 | `key := "user:123"` | `key := setting.KeyPrefix + "user:123"` |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| 热点数据无保护 | 可能缓存击穿，考虑加锁或预热 |
| 更新后未删缓存 | 数据修改后必须删除相关缓存 |
| 未传 Context | `gredis.Set(nil, ...)` 丢失链路追踪 |
| Model 层未处理 delete_cache | 更新操作需检查是否需要清缓存 |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 过期时间过长 | 数据时效性差，建议 10 分钟内 |
| 缓存 key 可读性差 | 建议包含业务含义 |
| ext 参数未利用 | 可传递额外日志信息便于排查 |

## 代码示例

```go
// ✅ 正确的缓存使用
func GetUserInfo(c *gin.Context, userId string) (*UserInfo, error) {
    key := setting.InterfaceCacheSetting.KeyPrefix + "user:" + userId
    
    // 1. 尝试读缓存
    cached, err := gredis.Get(c, gredis.InterfaceRedisClient, key, "GetUserInfo")
    if err != nil {
        logging.ErrorF(c, "[GetUserInfo] redis get error: %v", err)
        // 缓存错误不中断，继续查数据库
    }
    
    if len(cached) > 0 {
        var user UserInfo
        if err := json.Unmarshal(cached, &user); err == nil {
            return &user, nil
        }
    }
    
    // 2. 查数据库
    user, err := queryUserFromDB(c, userId)
    if err != nil {
        return nil, err
    }
    
    // 3. 写缓存（包括空结果防穿透）
    ttl := 10 * time.Minute
    if user == nil {
        ttl = 1 * time.Minute  // 空结果短过期
    }
    gredis.Set(c, gredis.InterfaceRedisClient, key, user, ttl, "GetUserInfo")
    
    return user, nil
}
```
