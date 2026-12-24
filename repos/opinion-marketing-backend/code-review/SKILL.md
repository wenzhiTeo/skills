---
name: code_review
description: Code review for Opinion Marketing Backend. Trigger on - review/检查/审查 code/staged/diff/changes/改动/变更, git diff, staged changes, 代码审查. Covers API, DB, Cache, Concurrency, Error, Logging, Security.
---

# 代码审查 Skill（调度器）

统一的代码审查入口。根据待审查的代码类型，**读取对应的子 Skill 文件获取详细规则**。

## 审查执行流程

```
1. 用户请求审查 → 触发 use_skill code_review
          ↓
2. 读取待审查代码（文件/diff）
          ↓
3. 分析代码特征，确定需要的子 Skills
          ↓
4. 用 read_file 读取 references/*.md 获取详细规则
          ↓
5. 执行审查，按严重程度汇总输出
```

## 子 Skill 触发规则

根据代码特征决定读取哪些子 skill 文件：

| 子 Skill | 触发条件 | 文件/关键词特征 |
|----------|---------|----------------|
| **api_review** | Controller/路由相关 | `controller/`, `router/`, `c.JSON`, `appG.Response`, `BindAndValid` |
| **db_review** | 数据库操作 | `database.Select`, `database.Exec`, `database.BQSelect`, `sql :=`, `.Query`, `.Exec` |
| **cache_review** | 缓存操作 | `gredis.`, `redis.`, `cache`, `InterfaceRedisClient` |
| **concurrency_review** | 并发代码 | `go func`, `sync.`, `chan `, `errgroup`, `powerGo`, `Mutex`, `WaitGroup` |
| **error_review** | 错误处理 | `if err`, `error`, `panic`, `recover` |
| **logging_review** | 日志相关 | `logging.`, `log.`, `ErrorF`, `InfoF` |
| **security_review** | 安全相关 | `auth`, `token`, `password`, `secret`, `middleware/auth` |

## 子 Skill 文件位置

**Base Directory**: `.codebuddy/skills/code-review/`

详细的检查规则在 `references/` 目录，审查时用 `read_file` 读取：

```
references/
├── api_review.md         # API 层审查规则
├── db_review.md          # 数据库审查规则
├── cache_review.md       # 缓存审查规则
├── concurrency_review.md # 并发审查规则（含 powerGo 白名单）
├── error_review.md       # 错误处理审查规则
├── logging_review.md     # 日志审查规则
└── security_review.md    # 安全审查规则
```

**示例**: 如果代码包含 `powerGo.New()`，则读取：
```
read_file: .codebuddy/skills/code-review/references/concurrency_review.md
```

## 使用方式 & 触发关键词

### 方式 1: 审查指定文件
```
请审查 services/xxx/xxx.go
检查 @services/xxx/xxx.go
```

### 方式 2: 审查 Git Diff（staged changes / 改动）
**触发关键词**: `staged`, `diff`, `changes`, `改动`, `变更`, `提交前检查`
```
检查 staged changes
帮我 review 最近的改动
审查一下准备提交的代码
帮我检查 git diff
```

**执行流程**:
1. 执行 `git diff --cached` 获取 staged changes
2. 若无 staged，执行 `git diff` 获取 unstaged changes
3. 解析 diff 中涉及的 `.go` 文件
4. 按文件读取完整代码（需要上下文才能准确审查）
5. 应用相应的 references 规则进行审查

### 方式 3: 指定审查类型
```
请只做 SQL 安全审查
只检查并发相关问题
```

---

## 输出格式

```markdown
## 代码审查结果

**审查范围**: `path/to/file.go` (或 Git Diff)
**触发的子 Skills**: api_review, db_review, error_review

---

### 🔴 Critical (必须修复)

- **文件**: `services/xxx/xxx.go:42`
  **类别**: DB
  **问题**: SQL 注入风险，使用字符串拼接构建 SQL
  **修复建议**: 使用占位符 `?` 和参数化查询

---

### 🟠 Major (建议修复)

- **文件**: `controller/xxx/xxx.go:28`
  **类别**: API
  **问题**: Controller 包含业务逻辑
  **修复建议**: 将业务逻辑移至 Service 层

---

### 🟡 Minor (可选优化)

- **文件**: `services/xxx/xxx.go:15`
  **类别**: Logging
  **问题**: 可添加 Debug 日志便于排查
  **修复建议**: 在关键节点添加 logging.DebugF

---

### ✅ 良好实践

- 正确使用了 `appG.Response` 统一响应
- SQL 查询使用了占位符
- 正确使用 powerGo 进行并发控制
```

---

## 快速检查清单

审查时按优先级检查：

### 🔴 安全类（最高优先）
- [ ] SQL 无字符串拼接
- [ ] 无硬编码密钥
- [ ] 敏感接口有认证
- [ ] 日志无敏感信息

### 🟠 正确性
- [ ] 所有 error 已检查
- [ ] 事务失败时 Rollback
- [ ] 裸 go func 有 recover（powerGo 除外）
- [ ] Context 正确传递

### 🟡 规范性
- [ ] 使用 appG.Response
- [ ] 使用 BindAndValid
- [ ] BigQuery 表名用 GetBigQueryTablesName

### ⚪ 性能
- [ ] 适当使用缓存
- [ ] 缓存有过期时间
- [ ] 并发有限制
