import type { ReactNode } from "react";

// The rotating code is mapped back to an authenticated preview in the audit log.
// It deliberately contains no employee name, login, signature or other secret.
export function Watermark({
  mark,
  children,
}: {
  mark?: string;
  children: ReactNode;
}) {
  return (
    <div className="protected-preview">
      {children}
      {mark && (
        <span className="preview-mark" aria-hidden="true">
          {mark}
        </span>
      )}
    </div>
  );
}
