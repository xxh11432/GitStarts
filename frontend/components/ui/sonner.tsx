'use client';

import { Toaster as Sonner, type ToasterProps } from 'sonner';

const Toaster = (props: ToasterProps) => {
  return (
    <Sonner
      position="bottom-right"
      className="toaster group"
      toastOptions={{
        classNames: {
          toast:
            'group toast !rounded-full !border !border-border !bg-card !px-4 !py-2.5 !text-[13px] !text-foreground !shadow-float',
          description: '!text-muted-foreground',
          actionButton: '!rounded-full !bg-primary !text-primary-foreground',
          cancelButton: '!rounded-full !bg-muted !text-muted-foreground',
        },
      }}
      {...props}
    />
  );
};

export { Toaster };
