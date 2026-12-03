import { notFound } from 'next/navigation';
import { UIKit } from './ui-kit';
export default function UIKitPage() {
  if (process.env.NODE_ENV !== 'development') notFound();
  return <UIKit />;
}
