# 移动登录和网页绑定契约

客户端只访问同一个 HTTPS 网关。先 GET /api/auth/csrf 取 token，保留 XSRF-TOKEN 和 GS_SESSION，以下 POST 使用 JSON、原 Cookie 和 X-XSRF-TOKEN。登录前的匿名会话也必须保留。成功登录或注册后服务端轮换会话并清除旧 CSRF，客户端重新取令牌，GET /api/auth/me 确认用户。所有身份响应禁用缓存。

## 手机号

| POST 路径 | 输入 | 结果 |
| --- | --- | --- |
| /api/auth/phone/send | phoneE164 | 202，challengeId、expiresIn、retryAfter，时间均为秒 |
| /api/auth/phone/verify | challengeId、字符串 code | 200，status 为 authenticated 或 registration_required。后者带 registrationTicket，尚未登录 |
| /api/auth/phone/register | registrationTicket | 仅用户明确确认后调用，201，status 为 authenticated |
| /api/account/phone/send | phoneE164 | 近期验证的登录会话，202，字段与登录发码相同 |
| /api/account/phone/bind | challengeId、字符串 code | 仅限原会话、原账号，204 |

使用 E.164 格式，也接受中国大陆 11 位本地手机号。腾讯云 SMS 2021-01-11 SendSms 每次仅发送一条，签名及模板由服务端提供，参数顺序为 6 位验证码、有效分钟数。仅在返回对应号码且逐条状态为 Ok 时激活挑战。明确失败或结果不确定都作废本次挑战，不自动重发，冷却期内继续限流。

Redis Lua 原子执行限流、激活、验证与消费。有效期 5 分钟，每个号码 60 秒冷却，每小时号码 5 次、来源 20 次、设备会话 10 次，全站每分钟 100 次、每天 3000 次。来源按入口 Nginx 看到的对端地址计算，经过 CDN 时需先配置可信边缘地址还原。设备维度使用匿名会话，清空 Cookie 后仍受号码、来源和总量约束。错误 5 次作废。同一号码同用途重发成功后旧码失效。微信和手机注册票据不能互用。注册票据只在同一会话 5 分钟内一次有效，取消无需请求。

## 微信移动应用授权

| POST 路径 | 输入 | 结果 |
| --- | --- | --- |
| /api/auth/wechat/start | 空对象 | 200，state、appId、expiresIn。回调前核对移动应用 AppID |
| /api/auth/wechat/exchange | code、state | 200，返回与手机验证相同的 status 和可选注册票据 |
| /api/auth/wechat/register | registrationTicket | 用户确认后调用，201 |
| /api/account/wechat/start | 空对象 | 已登录且近期验证，200，返回绑定用途的 state、appId、expiresIn |
| /api/account/wechat/bind | code、state | 原会话、原账号下绑定，204 |

state 按用途、会话和用户隔离，5 分钟内一次有效。兑换前消费 state，并保留 10 分钟的 code 防重放标记。Redis 只存带密钥的查找标记和受保护的身份。上游兑换通过固定 HTTPS 地址完成，超时不重放。回调取消时不发兑换请求。微信 access token、refresh token、UnionID 不回传，当前只按单个移动应用的 AppID 与 OpenID 识别。网站应用的扫码 code 不能提交到移动兑换接口，不跨 AppID 合并账号。

## 网页绑定移动微信

网页应用与移动应用的 AppID 和 OpenID 可以不同。网页“我的 → 账号设置”通过以下步骤验证移动应用中的身份。全部请求使用各自设备的独立会话，POST 均要求 CSRF。

1. 网页 GET /api/account/identities 读取 providers 和 recent。绑定需要最近 10 分钟验证过当前用户，否则用原 GitHub 账号重新授权。
2. 网页 POST /api/account/wechat/pair/start，空对象，得到一次性 pairingCode 与 expiresIn。只在本人 App 中输入该配对码。
3. 游客 App POST /api/auth/wechat/pair/start，提交 pairingCode，得到配对专用 state、appId 和 expiresIn。用户在微信授权后，App POST /api/auth/wechat/pair/exchange 提交 code 和 state，返回另一份 pairingCode 作为确认码。此步骤不会创建账号或登录。
4. 用户在原网页输入 App 确认码，点击确认后 POST /api/account/wechat/pair/confirm 提交 pairingCode。服务端再次检查近期登录、原账号与原会话，成功返回 204。不同时满足双方验证就不会绑定。两种短码分别为 12 位随机字符，每一步最多 5 分钟，禁止发送给他人，过期重来。
5. 回到 App 重新登录。后端通过 AppID 和 OpenID 找回同一个 users.id。若提示冲突，保留两个账号和原有数据。

## 错误与配置

| HTTP | code | 客户端行为 |
| --- | --- | --- |
| 400 | invalid_input | 请求或校验信息无效，检查输入或重新获取 |
| 401、403 | unauthorized、forbidden、recent_auth_required | 区分登录失效、请求校验和近期验证要求。绑定要求 10 分钟内验证过当前会话 |
| 409 | identity_conflict、already_authenticated | 不覆盖、不合并，先核对当前账号 |
| 429 | rate_limited | 等待 retryAfter 或 Retry-After，单位秒 |
| 503 | sms_unavailable、wechat_unavailable、auth_unavailable | 未配置、未送达或结果未知时提示手动重试，遵守剩余冷却 |

生产只在 backend 注入 README 列出的 IDENTITY、TENCENTCLOUD 和 WECHAT_MOBILE 配置。必须先执行[身份迁移](android-identities.md)。短信 SDK 禁止调试及自动重试。不要把 provider 原始错误、挑战、票据、验证码、完整号码或用户内容写入日志。

## 隔离测试

在仓库根目录执行 `python deploy/test_mobile_auth.py`。需 Python 3.10+、MySQL 8、Redis 5+、JDK 17、Maven 在 PATH 中。脚本使用随机端口、本机回环地址、临时数据目录和运行时凭据，无需 .env。Java 通过随机 HTTP 端口跑 Spring Security、Spring Session、Redis 脚本和 MySQL，替换实际发送适配器。不会向运营商投递。另在 backend 内执行 `mvn package` 运行单测。

尚未验证供应商签名、模板、短信投递、真实 GitHub OAuth 和公网代理。通过上述测试不等于真实渠道已配置。

## 网页回归

本机 OAuth 替身可验证 GitHub 回调、网页绑定和两种移动登录的用户 ID 一致，检查旧收藏、历史、额度和第二个账号的冲突。该用例也由上述隔离脚本执行。前端在 frontend 目录执行 `npm ci` 和 `npm run build`。使用临时目录安装 jsdom 26.1.0 并将 NODE_PATH 指向其 node_modules 后，执行 `node --test tests/bindings.test.cjs`。组件测试覆盖换号、取消、冲突、确认和近期验证提示。真实浏览器、多设备和供应商回调仍需要在预发布环境复核。网页仍只提供原有 GitHub 登录入口，纯移动账号不能直接用手机或微信登录网页。
