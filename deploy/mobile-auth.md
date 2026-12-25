# Android 登录与网页邮箱绑定

## 部署

先执行[身份迁移](android-identities.md)并核对 GitHub ID 回填。保留已有的身份保护密钥。停用旧登录和配对接口不会删除旧身份。若已有用户仅绑定了手机或微信，须在切换前为他们提供经过身份核实的迁移途径，否则退出后将无法登录原账号。不要按昵称或 GitHub 资料邮箱自动合并。

网页 GitHub OAuth App 保持独立。移动端在 GitHub 的 Redirect URIs 登记对应回调，关闭通配符。backend 配置 MOBILE_GITHUB_CLIENT_ID、MOBILE_GITHUB_CLIENT_SECRET 和默认回调 MOBILE_GITHUB_REDIRECT_URI。

正式版和调试版共用网关时，在同一移动 OAuth App 登记 release、debug 两个地址，默认回调使用 release，并设置 MOBILE_GITHUB_ALLOW_DEBUG=true。此开关默认关闭。预发布环境仍可单独配置 staging。

| 构建 | 回调 |
| --- | --- |
| debug | cn.gitstars.app.debug://oauth/github |
| staging | cn.gitstars.app.staging://oauth/github |
| release | cn.gitstars.app://oauth/github |

配置 SMTP_HOST、SMTP_PORT（默认 587）、SMTP_USERNAME、SMTP_PASSWORD 和 SMTP_FROM。发信服务需支持 STARTTLS 和证书主机名校验。密钥和发信授权密码仅注入 backend。部署时确保 HTTPS 网关透传协议并开启安全 Cookie。禁止记录授权码、票据、会话、邮件正文、原始邮箱和上游响应。

## 接口

客户端先 GET /api/auth/csrf，POST 均使用 JSON、原会话 Cookie 和 X-XSRF-TOKEN。成功登录后服务端轮换 GS_SESSION，客户端重新取 CSRF 并 GET /api/auth/me。时间均为秒。

| POST 路径 | 输入字段 | 成功响应 |
| --- | --- | --- |
| /api/auth/email/send | email | 202，challengeId、expiresIn、retryAfter |
| /api/auth/email/verify | challengeId、字符串 code | 200，登录结果 |
| /api/auth/github/start | redirectUri（可选，省略时使用默认回调） | 200，clientId、redirectUri、state、codeChallenge、expiresIn |
| /api/auth/github/exchange | state、code | 200，登录结果 |
| /api/auth/email/register 或 /api/auth/github/register | registrationTicket | 201，status 为 authenticated |
| /api/account/email/send | email | 202，同登录发码 |
| /api/account/email/bind | challengeId、字符串 code | 204，绑定到原账号 |

登录结果为 authenticated 或 registration_required。后者携带 registrationTicket，原会话、原渠道、5 分钟内一次有效，只在用户确认创建后提交。取消时丢弃。GitHub 身份按数字 ID 复用网页账号。网页 GET /api/account/identities 返回 providers 和 recent。邮箱绑定要求原用户在 10 分钟内完成验证。邮箱独立注册的账号不会自动取得已有网页账号数据。

App 在系统浏览器打开 https://github.com/login/oauth/authorize，传 client_id、redirect_uri、state、code_challenge 和 code_challenge_method=S256。服务端精确校验回调，将其与 PKCE verifier、state 和匿名会话绑定。兑换时只使用此次发起时选定的地址。state 仅可在 5 分钟内使用一次。服务端使用 GitHub 令牌接口和 /user 验证身份。App 不接收 GitHub 令牌。授权取消、过期或进程退出后须重新发起。

邮箱地址去除两端空白，域名转小写，保留本地部分大小写和加号。验证码为 6 位数字，5 分钟内有效，错 5 次失效。每个地址冷却 60 秒，每小时地址 5 次、来源 20 次、会话 10 次，全站每分钟 100 次、每天 3000 次。重发成功后同用途旧码失效，发送失败不会激活新码。400 检查输入或重新获取，409 禁止合并，429 遵循 Retry-After，503 可能返回 email_unavailable、github_unavailable 或 auth_unavailable。不要自动重放写请求。

## 验证

在 backend 执行 mvn test。根目录执行 python deploy/test_mobile_auth.py，需 JDK 17、Maven、MySQL 8、Redis 和 Python 3.10+。脚本使用临时数据库、独立 Redis、本地 GitHub 替身和模拟邮件投递。frontend 安装依赖后使用 jsdom 26.1.0（可通过 NODE_PATH 提供）执行 node --test tests/bindings.test.cjs。上线前还需实测真实授权、邮件送达和 HTTPS 网关。
