# Android 02 · 多身份迁移

现有 GitHub 网页账号继续使用同一个 users.id。身份查找只接受验证后的渠道标识。业务控制器和内部会话检查使用 BusinessPrincipal，运维入口要求 GitHub OAuth2UserPrincipal 且登录名命中白名单。保留原有 GitHub 主体的序列化版本。

## 数据与部署顺序

1. 先备份数据库，在隔离副本记录 users、favorites、conversations、comparisons 和 usage_daily 的行数与按 user_id 分组汇总。检查是否存在空白、非数字或重复的 GitHub UID，遇到异常先人工核实来源。
2. 使用有建表及回填权限的迁移账号在目标库执行 `deploy/init.sql`。已有数据卷需要显式执行。脚本新增 user_identities，按 GitHub UID 回填，重复执行跳过完全匹配项。遇到归属冲突时唯一键使语句失败，排查后重跑。禁止覆盖归属。
3. 以下查询结果应为 0。对比步骤 1 的汇总，随后再切换后端。与旧版并行期间产生的 GitHub 账号在下次登录时也会补齐身份。旧写入方退出后再执行一次脚本。
4. 使用单独的测试账号验证登录、/api/auth/me、收藏、历史、额度和网关会话。确认跨设备行为后再启用移动登录入口。

```sql
SELECT COUNT(*) AS missing
FROM users u LEFT JOIN user_identities i
  ON i.user_id=u.id AND i.provider='github'
 AND i.issuer='github.com' AND i.provider_uid=u.provider_uid
WHERE u.provider='github' AND i.id IS NULL;
```

本地回归可在已安装 Python 3 和 MySQL 8 客户端及服务端二进制文件的机器上执行 `python deploy/verify_identity_migration.py`。使用临时数据目录、随机命名的本机共享内存或独立 Unix socket，关闭网络监听。用例覆盖同邮箱不同 ID、旧收藏、会话、用量、重复迁移、两个唯一键和删除级联。另在 backend 目录用 JDK 17 执行 `mvn package`。

## 身份保护与回退

- 唯一键为 (provider, issuer, provider_uid)，另限制每个用户每种渠道至多一条。GitHub 使用 github.com 和原始数字 ID。手机使用 e164 和规范化号码，微信使用对应 AppID 和区分大小写的 OpenID。
- 手机及微信的 provider_uid 为分域 HMAC-SHA256 查找值，encrypted_uid 保存 Base64(12 字节随机 IV + AES-256-GCM 密文及认证标签)，附加认证数据为渠道、发行方和查找值。旧 users 表的非空字段对新移动账号只填渠道和随机兼容标识。
- 分别注入 IDENTITY_LOOKUP_KEY、IDENTITY_DATA_KEY 两把独立随机生成的 32 字节密钥，使用标准 Base64。密钥只交付给 backend，保证各实例一致，按环境隔离并和数据备份分开托管。缺失、格式错误或两个值相同时拒绝移动身份操作。不能直接替换查找密钥，轮换前要准备重加密与索引重建方案。
- 回退时先停用移动入口再回退服务。保留新表，旧版仍能使用 GitHub 原始身份。移动端新建的账号在旧版没有 GitHub 登录路径，回退期间应限制访问并告知用户。恢复后重新执行幂等回填和核验。没有生产库变更或真实登录测试。
