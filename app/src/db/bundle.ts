import type { SQLiteDatabase } from "expo-sqlite";

import { BUNDLE_VERSION } from "@/db/bundle-version";

export const BUNDLE_ASSET = require("@/assets/puzzle_bundle.db");
export const BUNDLE_DB_NAME = `puzzles_v${BUNDLE_VERSION}.db`;

const SUPPORTED_BUNDLE_FORMAT = 1;

export const UNSUPPORTED_FORMAT_ERROR = "UnsupportedBundleFormatError";

export async function initBundle(db: SQLiteDatabase) {
  const row = await db.getFirstAsync<{ user_version: number }>(
    "PRAGMA user_version"
  );
  if (row?.user_version !== SUPPORTED_BUNDLE_FORMAT) {
    throw Object.assign(
      new Error(`unsupported bundle format: ${row?.user_version ?? "unknown"}`),
      { name: UNSUPPORTED_FORMAT_ERROR }
    );
  }
  await db.execAsync("PRAGMA query_only = ON");
}
