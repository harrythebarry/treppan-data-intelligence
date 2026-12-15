import type { ComponentProps, ReactNode } from 'react';

export type ButtonVariant = 'default' | 'primary' | 'danger' | 'danger-solid' | 'ghost';

export type ButtonProps = ComponentProps<'button'> & {
  variant?: ButtonVariant;
  size?: 'md' | 'sm';
  /** Pressed / selected look (a toggle such as Follow). */
  on?: boolean;
  icon?: ReactNode;
};

/** Brain's button: default, primary (gold), danger, solid danger, ghost; `sm` for rows and headers. */
export function Button({ variant = 'default', size = 'md', on, icon, className, children, type = 'button', ...rest }: ButtonProps) {
  const cls = ['di-btn', variant === 'danger-solid' ? 'danger solid' : variant === 'default' ? '' : variant, size === 'sm' ? 'sm' : '', on ? 'on' : '', className ?? '']
    .filter(Boolean)
    .join(' ');
  return (
    <button type={type} className={cls} {...rest}>
      {icon}
      {children}
    </button>
  );
}
