import { redirect } from 'next/navigation';

export const dynamic = 'force-dynamic';

export default async function MatchPage({
  searchParams,
}: {
  searchParams: Promise<{ q?: string | string[] }>;
}) {
  const { q } = await searchParams;
  const query = typeof q === 'string' ? Array.from(q.trim()).slice(0, 4000).join('') : '';
  redirect(query ? `/chat?mode=match&q=${encodeURIComponent(query)}` : '/chat?mode=match');
}
