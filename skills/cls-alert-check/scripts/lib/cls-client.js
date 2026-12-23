'use strict';

/**
 * 腾讯云 CLS 纯 Node.js 零依赖客户端
 * - 签名: TC3-HMAC-SHA256 (v3)
 * - 支持: SearchLog (UseNewAnalysis: true), DescribeTopics (跨 region 查找)
 */

const https = require('https');
const crypto = require('crypto');

const CLS_HOST = 'cls.tencentcloudapi.com';
const CLS_VERSION = '2020-10-16';

const CLS_REGIONS = [
  'ap-beijing', 'ap-shanghai', 'ap-guangzhou', 'ap-chengdu', 'ap-chongqing',
  'ap-nanjing', 'ap-hongkong', 'ap-singapore', 'ap-bangkok', 'ap-jakarta',
  'ap-seoul', 'ap-tokyo', 'ap-shanghai-fsi', 'ap-shenzhen-fsi',
  'eu-frankfurt', 'na-ashburn', 'na-siliconvalley', 'sa-saopaulo'
];

function toBeijingRFC3339(dateOrMs = Date.now()) {
  const ms = dateOrMs instanceof Date ? dateOrMs.getTime() : Number(dateOrMs);
  const bj = new Date(ms + 8 * 3600 * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return (
    `${bj.getUTCFullYear()}-${pad(bj.getUTCMonth() + 1)}-${pad(bj.getUTCDate())}` +
    `T${pad(bj.getUTCHours())}:${pad(bj.getUTCMinutes())}:${pad(bj.getUTCSeconds())}+08:00`
  );
}

function parseTime(timeStr) {
  if (timeStr === null || timeStr === undefined || timeStr === '') return null;
  if (typeof timeStr === 'number') return timeStr;
  const s = String(timeStr).trim();
  if (/^\d+$/.test(s)) {
    const n = parseInt(s, 10);
    return s.length === 10 ? n * 1000 : n;
  }
  const relativeMatch = s.match(/^(\d+)([smhd])$/);
  if (relativeMatch) {
    const value = parseInt(relativeMatch[1], 10);
    const unit = relativeMatch[2];
    const multipliers = { s: 1000, m: 60000, h: 3600000, d: 86400000 };
    return Date.now() - value * multipliers[unit];
  }
  const parsed = new Date(s).getTime();
  if (Number.isNaN(parsed)) {
    throw new Error(`无法解析时间: ${timeStr}`);
  }
  return parsed;
}

function sha256(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function hmacSha256(key, data) {
  return crypto.createHmac('sha256', key).update(data).digest();
}

function buildTC3Auth(secretId, secretKey, payloadStr, timestamp) {
  const service = 'cls';
  const date = new Date(timestamp * 1000).toISOString().slice(0, 10);
  const canonicalRequest = [
    'POST', '/', '',
    `content-type:application/json\nhost:${CLS_HOST}\n`,
    'content-type;host',
    sha256(payloadStr)
  ].join('\n');

  const credentialScope = `${date}/${service}/tc3_request`;
  const stringToSign = [
    'TC3-HMAC-SHA256',
    timestamp,
    credentialScope,
    sha256(canonicalRequest)
  ].join('\n');

  const secretDate = hmacSha256(`TC3${secretKey}`, date);
  const secretService = hmacSha256(secretDate, service);
  const secretSigning = hmacSha256(secretService, 'tc3_request');
  const signature = crypto.createHmac('sha256', secretSigning).update(stringToSign).digest('hex');

  return `TC3-HMAC-SHA256 Credential=${secretId}/${credentialScope}, SignedHeaders=content-type;host, Signature=${signature}`;
}

function getCredentials(overrides = {}) {
  const secretId = overrides.secretId || process.env.TENCENTCLOUD_SECRET_ID;
  const secretKey = overrides.secretKey || process.env.TENCENTCLOUD_SECRET_KEY;
  if (!secretId || !secretKey) {
    throw new Error('缺少环境变量 TENCENTCLOUD_SECRET_ID 或 TENCENTCLOUD_SECRET_KEY');
  }
  return { secretId, secretKey };
}

function apiRequestOnce(action, payload, region, creds, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    const timestamp = Math.floor(Date.now() / 1000);
    const payloadStr = JSON.stringify(payload);
    const authorization = buildTC3Auth(creds.secretId, creds.secretKey, payloadStr, timestamp);

    const options = {
      hostname: CLS_HOST,
      path: '/',
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Host': CLS_HOST,
        'X-TC-Action': action,
        'X-TC-Version': CLS_VERSION,
        'X-TC-Timestamp': String(timestamp),
        'X-TC-Region': region,
        'Authorization': authorization
      }
    };

    const req = https.request(options, (res) => {
      let data = '';
      res.on('data', (chunk) => { data += chunk; });
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch {
          reject(new Error(`CLS 响应 JSON 解析失败 (HTTP ${res.statusCode}): ${data.substring(0, 300)}`));
        }
      });
    });

    req.setTimeout(timeoutMs, () => {
      req.destroy(new Error(`CLS API 请求超时 (${timeoutMs}ms): ${action}`));
    });
    req.on('error', reject);
    req.write(payloadStr);
    req.end();
  });
}

async function apiRequest(action, payload, region, opts = {}) {
  const creds = getCredentials(opts);
  const retries = opts.retries !== undefined ? opts.retries : 1;
  let lastErr;
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const resp = await apiRequestOnce(action, payload, region, creds, opts.timeoutMs || 30000);
      const errCode = resp?.Response?.Error?.Code || '';
      if (attempt < retries && /RequestLimitExceeded|InternalError/.test(errCode)) {
        await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
        continue;
      }
      return resp;
    } catch (err) {
      lastErr = err;
      if (attempt < retries) {
        await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
        continue;
      }
      throw lastErr;
    }
  }
  throw lastErr;
}

async function searchLogRaw({ topicId, region, from, to, query, limit = 100, sort = 'desc', syntaxRule = 1, context }, opts = {}) {
  const payload = {
    TopicId: topicId,
    From: typeof from === 'number' ? from : parseTime(from),
    To: typeof to === 'number' ? to : parseTime(to),
    Query: query || '*',
    Limit: limit,
    Sort: sort,
    SyntaxRule: syntaxRule,
    UseNewAnalysis: true
  };
  if (context) payload.Context = context;
  const data = await apiRequest('SearchLog', payload, region, opts);
  if (data?.Response?.Error) {
    const e = data.Response.Error;
    const err = new Error(`CLS API错误 [${e.Code}]: ${e.Message}`);
    err.clsCode = e.Code;
    throw err;
  }
  return data.Response;
}

async function findTopicByName(topicName, regions, opts = {}) {
  const searchRegions = regions && regions.length ? regions : CLS_REGIONS;
  const results = [];

  const scan = async (preciseSearch) => {
    await runWithConcurrency(searchRegions, 5, async (region) => {
      try {
        const resp = await apiRequest('DescribeTopics', {
          Filters: [{ Key: 'topicName', Values: [topicName] }],
          Offset: 0,
          Limit: 100,
          PreciseSearch: preciseSearch
        }, region, { ...opts, retries: 0 });
        if (resp?.Response?.Topics) {
          for (const topic of resp.Response.Topics) {
            results.push({
              region,
              topicId: topic.TopicId,
              topicName: topic.TopicName,
              logsetId: topic.LogsetId
            });
          }
        }
      } catch {
        // skip region errors silently
      }
    });
  };

  await scan(1);
  if (results.length === 0) {
    await scan(0);
  }
  return results;
}

async function runWithConcurrency(items, concurrency, worker) {
  const results = new Array(items.length);
  let cursor = 0;
  const workers = Array.from({ length: Math.min(concurrency, items.length) }, async () => {
    while (cursor < items.length) {
      const idx = cursor++;
      results[idx] = await worker(items[idx], idx);
    }
  });
  await Promise.all(workers);
  return results;
}

module.exports = {
  CLS_REGIONS,
  toBeijingRFC3339,
  parseTime,
  buildTC3Auth,
  apiRequest,
  searchLogRaw,
  findTopicByName,
  runWithConcurrency
};
