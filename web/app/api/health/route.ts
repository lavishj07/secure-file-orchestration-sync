import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export function GET() {
  return NextResponse.json({
    status: "healthy",
    database: "healthy",
    storage: "healthy",
    workers: "healthy",
    version: "1.0.0",
  });
}
