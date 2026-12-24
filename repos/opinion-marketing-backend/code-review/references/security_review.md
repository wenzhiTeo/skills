# 安全审查子 Skill

> 📌 **[SUB-SKILL LOADED: security_review]** - 已加载安全审查规则

## 项目背景
- 认证中间件: `middleware/auth.go` (`middleware.GetAuthInfo()`)
- JWT 配置: `setting.AppSetting.JwtSecret`
- 敏感配置: `conf/app.ini`

## 检查项

### 🔴 Critical

| 检查项 | 错误示例 | 正确示例 |
|--------|---------|---------|
| Token 泄露 | `logging.InfoF(c, "token=%s", token)` | 不记录 Token |
| Token 在响应中 | `{"token": userToken}` | 不返回 Token |
| 硬编码密钥 | `const secret = "xxx"` | `setting.AppSetting.JwtSecret` |
| 敏感接口无认证 | `api.POST("/delete", ...)` | `api.Use(auth.GetAuthInfo()).POST(...)` |

### 🟠 Major

| 检查项 | 说明 |
|--------|------|
| 日志含敏感信息 | password/phone/身份证/银行卡 |
| 操作前未校验权限 | 删除/修改操作需校验操作者权限 |
| 用户输入未转义 | 可能 XSS 攻击 |
| SQL 注入 | 见 db_review |

### 🟡 Minor

| 检查项 | 说明 |
|--------|------|
| 错误信息过详细 | 不应暴露内部错误给用户 |
| 接口无限流 | 可能被恶意刷接口 |

## 敏感信息清单

以下信息**禁止**出现在日志和响应中：

- `password` / `pwd`
- `token` / `access_token` / `refresh_token`
- `secret` / `api_key`
- `phone` / `mobile` / 手机号
- `id_card` / 身份证号
- `bank_card` / 银行卡号
- `email` (视场景)

## 代码示例

```go
// ✅ 正确的认证检查
// router/router.go
api := r.Group("api/v1/marketing/")
api.Use(middleware.GetAuthInfo())  // 添加认证中间件
{
    api.POST("/user/delete", user.DeleteUser)
}

// ✅ 正确的权限校验
func DeleteUser(c *gin.Context) {
    appG := app.Gin{C: c}
    
    // 获取当前用户
    currentUser := c.GetString("userId")
    
    // 校验权限
    if !hasPermission(currentUser, "delete_user") {
        appG.Response(http.StatusForbidden, e.ERROR_AUTH_CHECK_TOKEN_FAIL, nil, nil)
        return
    }
    
    // 执行删除...
}
```
