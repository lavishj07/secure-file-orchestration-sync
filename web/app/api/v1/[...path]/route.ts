import { NextRequest } from "next/server";
import { handleApi } from "@/lib/api";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function run(req: NextRequest, ctx: { params: { path: string[] } }) {
  return handleApi(req, ctx.params.path || []);
}

export const GET = run;
export const POST = run;
export const PUT = run;
export const PATCH = run;
export const DELETE = run;
export const OPTIONS = run;
