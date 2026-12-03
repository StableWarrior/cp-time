'use client';
import { useId, useState, type ReactNode, type ComponentProps } from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import * as PopoverPrimitive from '@radix-ui/react-popover';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import * as DropdownPrimitive from '@radix-ui/react-dropdown-menu';
import * as ContextPrimitive from '@radix-ui/react-context-menu';
import { Command } from 'cmdk';
import { X, Search, Check } from 'lucide-react';
import { IconButton, Button } from './button';
import { cn } from '../lib/cn';

type DialogProps = ComponentProps<typeof DialogPrimitive.Root> & {
  title: string;
  description?: string;
  trigger?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
  bodyFocusable?: boolean;
  onCloseAutoFocus?: ComponentProps<typeof DialogPrimitive.Content>['onCloseAutoFocus'];
  onOpenAutoFocus?: ComponentProps<typeof DialogPrimitive.Content>['onOpenAutoFocus'];
};
export function Dialog({
  title,
  description,
  trigger,
  children,
  footer,
  className,
  bodyFocusable = false,
  onCloseAutoFocus,
  onOpenAutoFocus,
  ...props
}: DialogProps) {
  const descriptionId = useId();
  return (
    <DialogPrimitive.Root {...props}>
      {trigger && <DialogPrimitive.Trigger asChild>{trigger}</DialogPrimitive.Trigger>}
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="ui-overlay" />
        <DialogPrimitive.Content
          className={cn('ui-dialog', className)}
          aria-describedby={description ? descriptionId : undefined}
          onCloseAutoFocus={onCloseAutoFocus}
          onOpenAutoFocus={onOpenAutoFocus}
        >
          <header className="ui-dialog-header">
            <div>
              <DialogPrimitive.Title>{title}</DialogPrimitive.Title>
              {description && (
                <DialogPrimitive.Description id={descriptionId}>
                  {description}
                </DialogPrimitive.Description>
              )}
            </div>
            <DialogPrimitive.Close asChild>
              <IconButton label="Закрыть">
                <X size={18} />
              </IconButton>
            </DialogPrimitive.Close>
          </header>
          <div
            className="ui-dialog-body"
            tabIndex={bodyFocusable ? 0 : undefined}
            role={bodyFocusable ? 'region' : undefined}
            aria-label={bodyFocusable ? title : undefined}
          >
            {children}
          </div>
          {footer && <footer className="ui-dialog-footer">{footer}</footer>}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
export function Drawer(props: DialogProps) {
  return <Dialog {...props} className={cn('ui-drawer', props.className)} />;
}
export function BottomSheet(props: DialogProps) {
  return <Dialog {...props} className={cn('ui-bottom-sheet', props.className)} />;
}
export function ConfirmDialog({
  title,
  description,
  trigger,
  onConfirm,
  confirmLabel = 'Подтвердить',
  danger = false,
}: {
  title: string;
  description: string;
  trigger: ReactNode;
  onConfirm: () => Promise<void> | void;
  confirmLabel?: string;
  danger?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return (
    <Dialog
      title={title}
      description={description}
      trigger={trigger}
      open={open}
      onOpenChange={(value) => {
        if (!busy) {
          setOpen(value);
          setError('');
        }
      }}
      footer={
        <>
          <Button variant="secondary" disabled={busy} onClick={() => setOpen(false)}>
            Отмена
          </Button>
          <Button
            loading={busy}
            variant={danger ? 'danger' : 'primary'}
            onClick={async () => {
              setBusy(true);
              setError('');
              try {
                await onConfirm();
                setOpen(false);
              } catch {
                setError('Не удалось выполнить действие. Повторите попытку.');
              } finally {
                setBusy(false);
              }
            }}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      {error && (
        <p role="alert" className="ui-field-error">
          {error}
        </p>
      )}
    </Dialog>
  );
}
export function Popover({
  trigger,
  children,
  label,
}: {
  trigger: ReactNode;
  children: ReactNode;
  label: string;
}) {
  return (
    <PopoverPrimitive.Root>
      <PopoverPrimitive.Trigger asChild>{trigger}</PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content aria-label={label} className="ui-popover" sideOffset={8}>
          {children}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
export function Tooltip({ children, content }: { children: ReactNode; content: string }) {
  return (
    <TooltipPrimitive.Provider delayDuration={350}>
      <TooltipPrimitive.Root>
        <TooltipPrimitive.Trigger asChild>{children}</TooltipPrimitive.Trigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content className="ui-tooltip" sideOffset={6}>
            {content}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </TooltipPrimitive.Root>
    </TooltipPrimitive.Provider>
  );
}
export type MenuAction = {
  label: string;
  onSelect: () => void;
  disabled?: boolean;
  danger?: boolean;
  selected?: boolean;
};
export function DropdownMenu({
  trigger,
  items,
  label,
}: {
  trigger: ReactNode;
  items: MenuAction[];
  label: string;
}) {
  return (
    <DropdownPrimitive.Root>
      <DropdownPrimitive.Trigger asChild>{trigger}</DropdownPrimitive.Trigger>
      <DropdownPrimitive.Portal>
        <DropdownPrimitive.Content
          aria-label={label}
          className="ui-menu"
          sideOffset={6}
          align="end"
        >
          {items.map((item) => (
            <DropdownPrimitive.Item
              key={item.label}
              className={cn('ui-menu-item', item.danger && 'ui-text-danger')}
              disabled={!!item.disabled}
              onSelect={item.onSelect}
              aria-current={item.selected ? true : undefined}
            >
              {item.selected && <Check size={14} aria-hidden="true" />}
              {item.label}
            </DropdownPrimitive.Item>
          ))}
        </DropdownPrimitive.Content>
      </DropdownPrimitive.Portal>
    </DropdownPrimitive.Root>
  );
}
export function ContextMenu({
  children,
  items,
  label,
}: {
  children: ReactNode;
  items: MenuAction[];
  label: string;
}) {
  return (
    <ContextPrimitive.Root>
      <ContextPrimitive.Trigger>{children}</ContextPrimitive.Trigger>
      <ContextPrimitive.Portal>
        <ContextPrimitive.Content aria-label={label} className="ui-menu">
          {items.map((item) => (
            <ContextPrimitive.Item
              key={item.label}
              className="ui-menu-item"
              disabled={!!item.disabled}
              onSelect={item.onSelect}
              aria-current={item.selected ? true : undefined}
            >
              {item.label}
            </ContextPrimitive.Item>
          ))}
        </ContextPrimitive.Content>
      </ContextPrimitive.Portal>
    </ContextPrimitive.Root>
  );
}
export function CommandPalette({
  open,
  onOpenChange,
  items,
}: {
  open: boolean;
  onOpenChange: (value: boolean) => void;
  items: MenuAction[];
}) {
  return (
    <Dialog title="Быстрый переход" open={open} onOpenChange={onOpenChange}>
      <Command label="Навигация" className="ui-command">
        <div className="ui-command-input">
          <Search size={16} />
          <Command.Input placeholder="Найти раздел…" aria-label="Найти раздел" />
        </div>
        <Command.List>
          <Command.Empty>Ничего не найдено</Command.Empty>
          {items.map((item) => (
            <Command.Item
              key={item.label}
              disabled={!!item.disabled}
              onSelect={() => {
                item.onSelect();
                onOpenChange(false);
              }}
            >
              {item.label}
            </Command.Item>
          ))}
        </Command.List>
      </Command>
    </Dialog>
  );
}
