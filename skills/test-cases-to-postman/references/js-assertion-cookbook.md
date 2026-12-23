# md 期望 → JS 断言 映射手册

AI 把 test_cases.md 的"期望"段翻译成 pm.test 断言时，**严格按本手册查**。
不在手册里的语义要么补到本手册，要么标 [MANUAL]。

> **默认变量 API**：`pm.collectionVariables.set/get`（见 gen_collection 模板）。
> 下文部分示例写 `pm.environment`，仅在使用 `newman -e environment.json` 工作流时适用。

## 通用模板

每条 case 的 exec 数组**必须**包含：

```javascript
// ① 基础检查（必有）
pm.test('HTTP 200 + code=0', function() {
  pm.response.to.have.status(200);
  pm.expect(pm.response.json().code).to.eql(0);
});

// ② 拿响应数据（命名约定见下表）
const list = pm.response.json().data.list;
// 或: const respData = pm.response.json().data;
// 注意：不要用 const data —— pm sandbox 已有全局 data，会 SyntaxError

// ③ 按 md 期望段拆出来的具体断言（一条期望 = 一个 pm.test）
pm.test('<人话描述>', function() {
  // 核心断言
});
```

## 命名约定

| 用途 | 推荐变量名 | 反例 |
|---|---|---|
| `data.list` | `list` | data, arr |
| `data` 整体 | `respData` | **data**（pm 全局冲突）, d, info |
| 跨用例传值 | `<编号>_<用途>`（如 `s03_desc_first_view`） | total1, temp |

---

## 1. 标量字段断言

### `field == value`
```javascript
list.forEach((it, idx) => pm.expect(it.country, `第${idx}行 post=${it.post_id}`).to.eql('ng'));
```

### `field != value`
```javascript
list.forEach((it, idx) => pm.expect(it.video_url, `第${idx}行 post=${it.post_id}`).to.not.eql(''));
```

### `field ∈ {a, b, c}`
```javascript
list.forEach((it, idx) => pm.expect(it.category, `第${idx}行 post=${it.post_id}`).to.be.oneOf(['technology', 'celebrity']));
```

### `field 为非空字符串`
```javascript
list.forEach((it, idx) => pm.expect(it.post_url, `第${idx}行 post=${it.post_id}`).to.be.a('string').that.is.not.empty);
```

### `field 为数组（不是 null）`
```javascript
list.forEach((it, idx) => pm.expect(it.image_urls, `第${idx}行 post=${it.post_id}`).to.be.an('array'));
```

### `field 含子串（大小写不敏感）`
```javascript
list.forEach((it, idx) => pm.expect(it.content_text.toLowerCase(), `第${idx}行 post=${it.post_id}`).to.include('ai'));
```

### `field 匹配正则`
```javascript
pm.expect(respData.has_data_date).to.match(/^\d{4}-\d{2}-\d{2}$/);
list.forEach((it, idx) => pm.expect(it.post_url, `第${idx}行 post=${it.post_id}`).to.match(/^https?:\/\/(www\.)?x\.com\//));
```

### `field 数值比较`
```javascript
pm.expect(respData.total).to.be.above(0);          // > 0
pm.expect(respData.total).to.be.at.least(10);      // >= 10
pm.expect(respData.total).to.eql(0);               // === 0
pm.expect(Math.abs(a - b)).to.be.at.most(5);       // |a - b| ≤ 5（带容差对账）
```

---

## 2. 列表整体断言

### `list 长度 == N` / `>= N` / `> 0`
```javascript
pm.expect(list).to.have.lengthOf(10);
pm.expect(list).to.be.an('array').that.is.not.empty;  // > 0
```

### `list 内某字段严格非递减/非递增`（排序断言）
```javascript
// 非递减（asc）
for (let i = 1; i < list.length; i++) {
  pm.expect(list[i].view_count, `第${i}项`).to.be.at.least(list[i-1].view_count);
}

// 非递增（desc）
for (let i = 1; i < list.length; i++) {
  pm.expect(list[i].view_count, `第${i}项`).to.be.at.most(list[i-1].view_count);
}
```

### `list 中字符串字段排序`（如 publish_time）
```javascript
// publish_time desc：用字符串比较即可（YYYY-MM-DD HH:MM:SS 字典序 = 时间序）
for (let i = 1; i < list.length; i++) {
  pm.expect(list[i].publish_time <= list[i-1].publish_time, `第${i}项 ${list[i].publish_time} > 上项 ${list[i-1].publish_time}`).to.be.true;
}
```

### `list 中至少出现 N 个 distinct 值`（验全量返回）
```javascript
const distinct = new Set(list.map(it => it.category));
pm.expect(distinct.size).to.be.at.least(2);
console.log('[X-XX] distinct categories:', [...distinct]);
```

### `list 中所有值 ⊆ 另一集合`（如 list.category ⊆ filter 选项）
```javascript
const allowed = JSON.parse(pm.environment.get('x_categories'));
list.forEach((it, idx) => {
  pm.expect(allowed, `第${idx}行 category='${it.category}' 不在 ${JSON.stringify(allowed)}`).to.include(it.category);
});
```

### `list 字段内多列联动公式`（如 engagement = like + retweet + reply）
```javascript
list.forEach((it, idx) => {
  const expected = it.like_count + it.retweet_count + it.reply_count;
  pm.expect(it.engagement, `第${idx}行 post=${it.post_id}: like=${it.like_count} + retweet=${it.retweet_count} + reply=${it.reply_count}`).to.eql(expected);
});
```

### `任一字段含子串`（搜索宽松匹配）
```javascript
list.forEach((it, idx) => {
  const ok = ['content_text', 'content_text_en', 'content_text_zh'].some(k => (it[k] || '').toLowerCase().includes('music'));
  pm.expect(ok, `第${idx}行 post=${it.post_id} text='${(it.content_text||'').slice(0,40)}' en='${(it.content_text_en||'').slice(0,40)}'`).to.be.true;
});
```

---

## 3. 对象 / 字段存在性断言

### `必备字段齐全`
```javascript
const required = ['post_id', 'publish_time', 'country', 'category', 'view_count', 'like_count'];
pm.test('必备字段齐全', function() {
  required.forEach(k => pm.expect(it, `字段 ${k} 缺失`).to.have.property(k));
});
```

### `对象所有 key 等于精确集合`
```javascript
opts.forEach((o, idx) => pm.expect(o, `第${idx}项`).to.have.all.keys('value', 'label_en', 'label_zh'));
```

### `对象所有 value 满足条件`（如 max 全 0）
```javascript
Object.entries(respData.max).forEach(([k, v]) => pm.expect(v, `max.${k}`).to.eql(0));
```

---

## 4. 业务码断言

### `code === 0`（成功）
```javascript
pm.expect(pm.response.json().code).to.eql(0);
```

### `code ∈ {400, 4000}`（参数校验失败 —— 项目两套码并存）
```javascript
pm.test('业务 code ∈ {400, 4000}', function() {
  pm.expect(pm.response.json().code).to.be.oneOf([400, 4000]);
});
```

### `code !== 500`（不能裸抛异常）
```javascript
pm.test('code !== 500', function() {
  pm.expect(pm.response.json().code).to.not.eql(500);
});
```

---

## 5. 跨用例传值

### Step 1：写入环境变量（set）
```javascript
const total_a = pm.response.json().data.total;
pm.environment.set('total_a', total_a);
console.log('[X-05a] 记下 total_a =', total_a);  // 必加 console，便于报告里追踪
pm.test('total > 0', function() { pm.expect(total_a).to.be.above(0); });
```

### Step 2：读取并对账（get）
```javascript
const total_b = pm.response.json().data.total;
const total_a = parseInt(pm.environment.get('total_a'), 10);  // 注意：环境变量都是字符串，要 parseInt
console.log('[X-05b] total_a =', total_a, ' total_b =', total_b, ' 差 =', Math.abs(total_b - total_a));

// 必加防御：上一步如果失败/没跑，total_a 取出来是空字符串
pm.test('total_a 已由 X-05a 写入（请按顺序运行）', function() {
  pm.expect(total_a).to.be.a('number').that.is.above(0);
});

pm.test('|total_b - total_a| ≤ 5', function() {
  pm.expect(Math.abs(total_b - total_a)).to.be.at.most(5);
});
```

### 传集合（如 post_ids 列表）
```javascript
// Step 1：写入
const post_ids = list.map(it => it.post_id);
pm.environment.set('e02_page1_post_ids', JSON.stringify(post_ids));

// Step 2：读取
const page1Raw = pm.environment.get('e02_page1_post_ids');
pm.test('e02_page1_post_ids 已由 E-02a 写入', function() { pm.expect(page1Raw).to.be.a('string').that.is.not.empty; });
const page1 = new Set(JSON.parse(page1Raw));
pm.test('page=2 任何 post_id 都不在 page=1', function() {
  list.forEach((it, idx) => pm.expect(page1.has(it.post_id), `第${idx}行 post_id=${it.post_id} 在 page=1 中重复`).to.be.false);
});
```

---

## 6. 不可机械化的处理（[MANUAL] 标记）

md 期望出现以下情况，**不要硬翻断言**，改成只跑 happy + console.log：

| 情况 | 怎么办 |
|---|---|
| 跨数据源对账（"接口 total ≈ BQ COUNT(DISTINCT)"） | console.log 接口 total，让人去 BQ 跑对照 |
| 模糊语义（"返回数据合理"、"看起来正常"） | console.log 关键字段，标 [MANUAL] |
| 主观判断（"author_avatar URL 是否有效"） | 不发 HTTP 请求验，标 [MANUAL] |
| 跨渠道对比（渠道 A 与渠道 B 选项不同） | 拆 2 个 case 分别记录，最后一个 case 比对（如能机械化） |

模板：
```javascript
// case name: "[B-01] 跨 BQ 对账 [MANUAL]"
pm.test('HTTP 200 + code=0', function() {
  pm.response.to.have.status(200);
  pm.expect(pm.response.json().code).to.eql(0);
});
const respData = pm.response.json().data;
console.log('[B-01 MANUAL] 接口 total =', respData.total, '；请用 BQ COUNT(DISTINCT post_id) 对照（容忍 ±10）');
pm.test('total > 0（去重粒度核对见 console，需人工对账 BQ）', function() {
  pm.expect(respData.total).to.be.above(0);
});
```

---

## 7. 常见反例（不要这样写）

### ❌ 用 `const data` —— pm 全局冲突
```javascript
// 错
const data = pm.response.json().data;  // SyntaxError: Identifier 'data' has already been declared

// 对
const respData = pm.response.json().data;
```

### ❌ 没用错误信息参数 —— 失败时定位不到第几行
```javascript
// 错（失败时只显示 expected 'a' to eql 'b'，不知道第几行）
list.forEach(it => pm.expect(it.country).to.eql('ng'));

// 对（失败时显示"第 7 行 post=1000000000000000001: expected 'global' to eql 'ng'"）
list.forEach((it, idx) => pm.expect(it.country, `第${idx}行 post=${it.post_id}`).to.eql('ng'));
```

### ❌ 加 md 没说的检查
```javascript
// 错（md 没要求 page_size 上限，自作主张加）
pm.expect(respData.list.length).to.be.at.most(1000);
```

### ❌ `Math.max(...list.field)` 当作天然 desc 验证
```javascript
// 错（这只验证最大值，不验证整体排序）
pm.expect(list[0].view_count).to.eql(Math.max(...list.map(it => it.view_count)));

// 对（验证相邻非递增，才是排序检查）
for (let i = 1; i < list.length; i++) {
  pm.expect(list[i].view_count, `第${i}项`).to.be.at.most(list[i-1].view_count);
}
```

### ❌ 忘了 set_env 的 防御
```javascript
// 错（上一步如果没跑，total_a = '' 数值比较全 false）
const total_a = parseInt(pm.environment.get('total_a'), 10);
pm.expect(Math.abs(total_b - total_a)).to.be.at.most(5);  // total_a=NaN，比较结果不确定

// 对
const total_a = parseInt(pm.environment.get('total_a'), 10);
pm.test('total_a 已由 X-05a 写入', function() { pm.expect(total_a).to.be.a('number').that.is.above(0); });
pm.expect(Math.abs(total_b - total_a)).to.be.at.most(5);
```

---

## 8. 翻译时的判断流程

```
读 md 一条用例的"期望"段
   ↓
是否含跨数据源 / 模糊语义 / 主观判断？
   ├─ 是 → 标 [MANUAL]，按 §6 处理
   └─ 否 ↓

是否需要跨用例传值？
   ├─ 是 → 拆 set + get 至少 2 个 case，按 §5 处理
   └─ 否 ↓

按 §1~§4 找映射模板填充：
   - 标量断言 → §1
   - 列表整体断言 → §2
   - 字段存在性 → §3
   - 业务码 → §4
   ↓
检查反例清单 §7 → 写出 exec 数组
```
