import { readFile } from "fs/promises";
import { NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

/**
 * Demo seam: expose the seeded demo account to the login page so the
 * "Use the demo account" button can drive the REAL /auth/login path.
 * Only enabled when DW_DEMO_TOKEN_FILE is set on the web server (dev/demo).
 */
export async function GET() {
  const file = process.env.DW_DEMO_TOKEN_FILE;
  if (!file) {
    return NextResponse.json({ available: false });
  }
  try {
    const token = (await readFile(file, "utf8")).trim();
    if (!token.startsWith("dwt_")) {
      return NextResponse.json({ available: false });
    }
    // the sibling demo_user.txt holds "email\npassword"
    const m = file.match(/^(.*[/\\])demo_token\.txt$/);
    if (!m) return NextResponse.json({ available: false });
    const userFile = `${m[1]}demo_user.txt`;
    const creds = (await readFile(userFile, "utf8")).split("\n").map((l) => l.trim());
    if (creds.length < 2 || !creds[0].includes("@") || !creds[1]) {
      return NextResponse.json({ available: false });
    }
    return NextResponse.json({
      available: true,
      email: creds[0],
      password: creds[1],
    });
  } catch {
    return NextResponse.json({ available: false });
  }
}
