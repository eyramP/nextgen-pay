/** For someone who was taken off a team, or works for us */
export function NoBusiness({ email }: { email: string }) {
  return (
    <div className="flex max-w-prose flex-col gap-2">
      <h1 className="text-3xl font-extrabold tracking-tight">
        No business yet
      </h1>
      <p>
        Your account isn&apos;t part of a business. Ask the owner to add{" "}
        <span className="font-medium wrap-anywhere">{email}</span>.
      </p>
    </div>
  );
}
