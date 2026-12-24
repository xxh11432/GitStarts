'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, MessageCircle, Smartphone } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { loginHref } from '@/lib/client';
import {
  bindPhone, BindingError, type Bindings, confirmPair,
  getBindings, sendPhone, startPair,
} from '@/lib/identities';

type Method = 'phone' | 'wechat';

export default function IdentityBindings() {
  const [status, setStatus] = useState<Bindings>();
  const [method, setMethod] = useState<Method>();
  const [phone, setPhone] = useState('');
  const [challenge, setChallenge] = useState('');
  const [code, setCode] = useState('');
  const [pair, setPair] = useState('');
  const [proof, setProof] = useState('');
  const [until, setUntil] = useState(0);
  const [expiry, setExpiry] = useState(0);
  const [now, setNow] = useState(0);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const remaining = Math.max(0, Math.ceil((until - now) / 1000));
  const expired = expiry > 0 && now >= expiry;

  const cancel = () => {
    setMethod(undefined);
    setPhone('');
    setChallenge('');
    setCode('');
    setPair('');
    setProof('');
    setError('');
    setMessage('');
    setExpiry(0);
    setUntil(0);
  };

  const execute = async (action: () => Promise<void>) => {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      await action();
    } catch (e) {
      if (e instanceof BindingError) {
        setError(e.message);
        if (e.retryAfter > 0) {
          setNow(Date.now());
          setUntil(Date.now() + e.retryAfter * 1000);
        }
        if (e.reverify) setStatus(old => ({ providers: old?.providers ?? [], recent: false }));
      } else {
        setError('无法确认结果，请刷新绑定状态后再决定是否重试。');
      }
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const refresh = async () => { setStatus(await getBindings()); };
  useEffect(() => { void execute(refresh); }, []);
  useEffect(() => {
    if (!until && !expiry) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [until, expiry]);

  const send = () => execute(async () => {
    const result = await sendPhone(phone.trim());
    setCode('');
    setChallenge(result.challengeId);
    setNow(Date.now());
    setUntil(Date.now() + result.retryAfter * 1000);
    setExpiry(Date.now() + result.expiresIn * 1000);
    setMessage('验证码已发送，只能用于绑定当前账号。');
  });
  const begin = () => execute(async () => {
    const result = await startPair();
    setPair(result.pairingCode);
    setProof('');
    setNow(Date.now());
    setExpiry(Date.now() + result.expiresIn * 1000);
  });
  const confirm = () => execute(async () => {
    if (method === 'phone') await bindPhone(challenge, code);
    else await confirmPair(proof);
    cancel();
    setMessage('已绑定。回到 GitStars App，使用该方式登录即可查看此账号的数据。');
    await refresh();
  });

  return (
    <section id="identities" className="scroll-mt-20 rounded-xl border border-border bg-card p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-base font-semibold">账号设置 · 绑定登录方式</h2>
        <Button variant="ghost" size="sm" disabled={busy}
          onClick={() => { cancel(); void execute(refresh); }}>刷新状态</Button>
      </div>
      <p className="mb-4 mt-1 text-xs leading-relaxed text-muted-foreground">
        绑定后，App 将使用本账号的收藏、历史和额度。请只绑定你本人控制的手机号和微信。
      </p>
      {!status && busy && <p role="status" className="text-sm">正在读取绑定状态…</p>}
      {status && (['phone', 'wechat'] as const).map(key => {
        const linked = status.providers.includes(key);
        const Icon = key === 'phone' ? Smartphone : MessageCircle;
        return (
          <div key={key} className="flex items-center gap-3 border-t border-border py-3 text-sm">
            <Icon className="size-4" aria-hidden />
            <span className="grow">{key === 'phone' ? '手机号' : '微信'}</span>
            {linked ? <span className="flex items-center gap-1 text-xs"><Check className="size-4" />已绑定</span> :
              <Button variant="outline" size="sm" disabled={busy || !status.recent || method === key}
                onClick={() => { cancel(); setMethod(key); }}>
                {key === 'phone' ? '绑定手机号' : '绑定微信'}
              </Button>}
          </div>
        );
      })}
      {status && !status.recent && (
        <p className="mt-2 text-sm">
          为保护账号，绑定前请先
          <a href={loginHref('/me#identities')} className="font-medium text-primary underline">重新验证 GitHub 身份</a>。
        </p>
      )}
      {status?.recent && method && (
        <div className="mt-2 flex max-w-lg flex-col gap-3 rounded-lg border border-border bg-background p-4">
          {method === 'phone' ? <>
            <label htmlFor="bind-phone" className="text-sm font-medium">手机号码</label>
            <div className="flex gap-2">
              <Input id="bind-phone" type="tel" autoComplete="off" placeholder="输入手机号或国际号码"
                disabled={busy} value={phone} maxLength={16}
                onChange={e => { setPhone(e.target.value); setChallenge(''); setCode(''); setUntil(0);
                  setMessage(''); setError(''); setExpiry(0); }} />
              <Button variant="outline" disabled={busy || remaining > 0 || !/^(1[3-9]\d{9}|\+[1-9]\d{7,14})$/.test(phone.trim())}
                onClick={() => void send()}>{remaining ? `${remaining} 秒` : '获取验证码'}</Button>
            </div>
            {challenge && <><label htmlFor="bind-code" className="text-sm font-medium">6 位短信验证码</label>
              <Input id="bind-code" inputMode="numeric" maxLength={6} value={code} disabled={busy}
                autoComplete="one-time-code" onChange={e => setCode(e.target.value.replace(/\D/g, ''))} /></>}
          </> : <>
            <p className="text-xs leading-relaxed text-muted-foreground">
              在 GitStars App 登录页选择“绑定网页账号”，输入下方配对码并通过微信授权。请勿与其他人交换配对码或确认码。
            </p>
            {(!pair || expired) ? <Button variant="outline" disabled={busy}
              onClick={() => void begin()}>生成配对码</Button> :
              <><div className="font-mono text-xl font-semibold tracking-widest">{pair.match(/.{1,4}/g)?.join(' ')}</div>
                <label className="text-sm font-medium" htmlFor="bind-proof">输入 App 显示的确认码</label>
                <Input id="bind-proof" autoComplete="off" value={proof} disabled={busy} maxLength={16}
                  onChange={e => setProof(e.target.value.replace(/[ -]/g, '').toUpperCase())} /></>}
          </>}
          {expired && <p className="text-xs text-destructive">已过期，请重新获取。</p>}
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => void confirm()} disabled={busy || expired ||
              (method === 'phone' ? !challenge || code.length !== 6 : !pair || proof.length !== 12)}>
              确认绑定
            </Button>
            <Button variant="ghost" disabled={busy} onClick={cancel}>取消</Button>
          </div>
        </div>
      )}
      <div aria-live="polite">
        {error && <p className="mt-3 text-sm text-destructive">{error}</p>}
        {message && <p className="mt-3 text-sm text-primary">{message}</p>}
      </div>
    </section>
  );
}
