'use client';
import type { ComponentProps, ReactNode } from 'react';
import * as AvatarPrimitive from '@radix-ui/react-avatar';
import * as ProgressPrimitive from '@radix-ui/react-progress';
import {
  AlertCircle,
  Check,
  Clock3,
  FileText,
  LockKeyhole,
  RotateCcw,
  LoaderCircle,
} from 'lucide-react';
import { cn } from '../lib/cn';
import { Button } from './button';

export function Badge({
  tone = 'neutral',
  className,
  ...props
}: ComponentProps<'span'> & { tone?: 'neutral' | 'success' | 'warning' | 'danger' | 'info' }) {
  return <span className={cn('ui-badge', `ui-badge-${tone}`, className)} {...props} />;
}
const statuses = {
  DRAFT: { label: 'Черновик', tone: 'neutral', Icon: FileText },
  PENDING_APPROVAL: { label: 'На согласовании', tone: 'warning', Icon: Clock3 },
  RETURNED: { label: 'Возвращён', tone: 'danger', Icon: RotateCcw },
  APPROVED: { label: 'Согласован', tone: 'success', Icon: Check },
  CLOSED: { label: 'Закрыт', tone: 'neutral', Icon: LockKeyhole },
} as const;
export type TimesheetState = keyof typeof statuses;
export function StatusBadge({ status }: { status: TimesheetState }) {
  const { Icon, label, tone } = statuses[status];
  return (
    <Badge tone={tone}>
      <Icon size={12} aria-hidden="true" />
      {label}
    </Badge>
  );
}
export const TimesheetStatus = StatusBadge;
export function Avatar({ name, src }: { name: string; src?: string }) {
  const initials = name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toLocaleUpperCase('ru');
  return (
    <AvatarPrimitive.Root className="ui-avatar">
      <AvatarPrimitive.Image src={src} alt={name} />
      <AvatarPrimitive.Fallback title={name}>{initials || '?'}</AvatarPrimitive.Fallback>
    </AvatarPrimitive.Root>
  );
}
export const EmployeeAvatar = Avatar;
export function Progress({ value, label }: { value: number; label: string }) {
  const percent = Math.max(0, Math.min(100, value));
  return (
    <ProgressPrimitive.Root value={percent} className="ui-progress" aria-label={label}>
      <ProgressPrimitive.Indicator
        className="ui-progress-fill"
        style={{ transform: `translateX(-${100 - percent}%)` }}
      />
    </ProgressPrimitive.Root>
  );
}
export function Spinner({ label = 'Загрузка' }: { label?: string }) {
  return (
    <span role="status" className="ui-spinner">
      <LoaderCircle size={18} className="ui-spin" aria-hidden="true" />
      <span className="ui-sr-only">{label}</span>
    </span>
  );
}
export function Skeleton({ className, ...props }: ComponentProps<'div'>) {
  return <div className={cn('ui-skeleton', className)} aria-hidden="true" {...props} />;
}
export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="ui-empty">
      {icon && (
        <div className="ui-empty-icon" aria-hidden="true">
          {icon}
        </div>
      )}
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {action}
    </div>
  );
}
export function ErrorState({
  title = 'Не удалось загрузить данные',
  description = 'Проверьте соединение и повторите запрос.',
  onRetry,
  correlationId,
}: {
  title?: string;
  description?: string;
  onRetry?: () => void;
  correlationId?: string;
}) {
  return (
    <div className="ui-error" role="alert">
      <AlertCircle size={20} aria-hidden="true" />
      <div>
        <h3>{title}</h3>
        <p>{description}</p>
        {correlationId && <small>Код обращения: {correlationId}</small>}
        {onRetry && (
          <Button variant="secondary" onClick={onRetry}>
            Повторить
          </Button>
        )}
      </div>
    </div>
  );
}
