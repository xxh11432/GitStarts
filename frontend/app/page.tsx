import { Suspense } from 'react';

import HomeComposer from '@/components/HomeComposer';
import HomeSections, { HomeSectionsSkeleton } from '@/components/HomeSections';

export const dynamic = 'force-dynamic';

export default function HomePage() {
  return (
    <div className="flex flex-col">
      <section className="mx-auto w-full max-w-[820px] pb-4 pt-9 text-center sm:pt-12">
        <h1 className="font-serif text-[clamp(30px,4vw,44px)] font-semibold leading-[1.22] tracking-[-0.022em] text-foreground">
          描述你的想法
          <br />
          找到能直接跑起来的开源项目
        </h1>
        <p className="mx-auto mt-3.5 max-w-[580px] text-[15px] leading-[1.7] text-muted-foreground">
          按真实场景语义召回候选，对照 README 与配置文件证据完成 8 维横向选型。
        </p>

        <HomeComposer />
      </section>

      <Suspense fallback={<HomeSectionsSkeleton />}>
        <HomeSections />
      </Suspense>
    </div>
  );
}
