import { NextResponse } from "next/server";

import { getSession } from "@/lib/session";
import { prisma } from "@/lib/db";

export async function GET(request: Request) {
  const session = await getSession();
  if (!session) {
    return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  }

  const url = new URL(request.url);
  const page = Number(url.searchParams.get("page") ?? "1");

  const posts = await prisma.post.findMany({
    where: { authorId: session.userId },
    orderBy: { createdAt: "desc" },
    skip: (page - 1) * 20,
    take: 20,
  });

  return NextResponse.json({ posts, page });
}
