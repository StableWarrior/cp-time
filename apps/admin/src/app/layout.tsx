import type { Metadata, Viewport } from 'next';
import type { ReactNode } from 'react';
import { themeScript } from '@cp-time/ui';
import { Providers } from '../components/providers';
import './globals.css';
export const metadata: Metadata = {
  title: { default: 'CP Time — учёт рабочего времени', template: '%s · CP Time' },
  description: 'Учёт рабочего времени «Цифрового Приморья»',
  robots: { index: false, follow: false },
};
export const viewport: Viewport = { width: 'device-width', initialScale: 1 };
export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ru" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
