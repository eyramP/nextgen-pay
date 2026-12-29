import type { ReactNode } from "react";

/** Something about money that someone should know, and what they can do */
export function Message({
  title,
  text,
  details,
  children,
}: {
  title: string;
  text: string;
  details?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-input p-5">
      <div className="min-w-0">
        <h2 className="text-xl font-bold wrap-anywhere">{title}</h2>
        <p>{text}</p>
        {details}
      </div>
      {children}
    </div>
  );
}
