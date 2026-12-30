import { notFound, redirect } from "next/navigation";

import { isId } from "@/lib/id";

/** Opens a certificate. On the way here someone whose short access cookie ran out gets a
 * new one, which the API's own address can't do */
export async function GET(
  _: Request,
  { params }: RouteContext<"/staff/papers/[id]">,
) {
  const { id } = await params;
  if (!isId(id)) notFound();
  redirect(`/api/v1/staff/papers/${id}/file`);
}
