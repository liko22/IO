import type { ReactNode } from 'react';

export interface NoticeProps {
  /** `error` is announced immediately (`role="alert"`), `info` politely (`role="status"`). */
  tone: 'error' | 'info';
  children: ReactNode;
}

export function Notice({ tone, children }: NoticeProps) {
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`notice notice-${tone}`}>
      {children}
    </div>
  );
}
