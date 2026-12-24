import { CSRF_HEADER, ensureCsrfToken, PUBLIC_API_BASE } from './client';

export interface Bindings {
  providers: string[];
  recent: boolean;
}

export interface SmsChallenge {
  challengeId: string;
  retryAfter: number;
  expiresIn: number;
}

export interface Pair {
  pairingCode: string;
  expiresIn: number;
}

export class BindingError extends Error {
  constructor(message: string, readonly retryAfter = 0, readonly reverify = false) {
    super(message);
  }
}

async function request<T>(path: string, body?: Record<string, string>): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' });
  if (body) {
    headers.set('Content-Type', 'application/json');
    headers.set(CSRF_HEADER, await ensureCsrfToken());
  }
  const response = await fetch(`${PUBLIC_API_BASE}/account/${path}`, {
    method: body ? 'POST' : 'GET', headers,
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'include', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({})) as { code?: string; retryAfter?: number };
    const retry = Number(error.retryAfter || response.headers.get('Retry-After')) || 0;
    if (response.status === 401 || response.status === 403) {
      throw new BindingError('请重新验证原 GitHub 账号，再回来绑定。', 0, true);
    }
    if (response.status === 409) {
      throw new BindingError('登录方式已绑定，请使用原账号或联系支持。账号和数据不会合并。');
    }
    if (response.status === 429) throw new BindingError('操作频繁，请稍后再试。', retry);
    if (response.status === 400) throw new BindingError('验证信息有误或已过期，请检查后重试。');
    throw new BindingError('绑定服务暂不可用，请稍后重试。', retry);
  }
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export const getBindings = () => request<Bindings>('identities');
export const sendPhone = (phoneE164: string) => request<SmsChallenge>('phone/send', { phoneE164 });
export const bindPhone = (challengeId: string, code: string) =>
  request<void>('phone/bind', { challengeId, code });
export const startPair = () => request<Pair>('wechat/pair/start', {});
export const confirmPair = (pairingCode: string) => request<void>('wechat/pair/confirm', { pairingCode });
