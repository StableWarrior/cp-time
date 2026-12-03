'use client';
import type { ComponentProps, ReactNode } from 'react';
import { Slot } from '@radix-ui/react-slot';
import { LoaderCircle } from 'lucide-react';
import { cva, type VariantProps } from 'class-variance-authority';
import { cn } from '../lib/cn';

// shadcn-style owned primitives: variants + Slot; visual rules live in shared tokens.
export const buttonVariants = cva('ui-button', {
  variants: {
    variant: {
      primary: 'ui-button-primary',
      secondary: 'ui-button-secondary',
      ghost: 'ui-button-ghost',
      danger: 'ui-button-danger',
    },
    size: {
      default: '',
      small: 'ui-button-small',
      large: 'ui-button-large',
      icon: 'ui-button-icon',
    },
  },
  defaultVariants: { variant: 'primary', size: 'default' },
});
export type ButtonProps = ComponentProps<'button'> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean; loading?: boolean };
export function Button({
  className,
  variant,
  size,
  asChild = false,
  loading = false,
  disabled,
  children,
  ...props
}: ButtonProps) {
  if (asChild)
    return (
      <Slot className={cn(buttonVariants({ variant, size }), className)} {...props}>
        {children}
      </Slot>
    );
  return (
    <button
      type="button"
      className={cn(buttonVariants({ variant, size }), className)}
      disabled={disabled || loading}
      aria-busy={loading}
      {...props}
    >
      {loading && (
        <LoaderCircle className="ui-spin ui-button-loader" size={16} aria-hidden="true" />
      )}
      {children}
    </button>
  );
}
export function IconButton({
  label,
  children,
  ...props
}: Omit<ButtonProps, 'size' | 'children'> & { label: string; children: ReactNode }) {
  return (
    <Button variant="ghost" size="icon" aria-label={label} {...props}>
      {children}
    </Button>
  );
}
