import type { ReactNode } from "react";

export function PageHeader({
  title,
  purpose,
  children,
}: Readonly<{ title: ReactNode; purpose: ReactNode; children?: ReactNode }>) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        <p className="muted">{purpose}</p>
      </div>
      {children && <div className="actions">{children}</div>}
    </header>
  );
}
