import type { SQLiteDatabase } from "expo-sqlite";

import { BUNDLE_VERSION } from "@/db/bundle-version";

export const BUNDLE_ASSET = require("@/assets/puzzle_bundle.db");
export const BUNDLE_DB_NAME = `puzzles_v${BUNDLE_VERSION}.db`;

const SUPPORTED_BUNDLE_FORMAT = 1; // schema version that supports current bundle_format

export const UNSUPPORTED_FORMAT_ERROR = "UnsupportedBundleFormatError";

async function readUserVersion(db: SQLiteDatabase) {
  const versionRow = await db.getFirstAsync<{ user_version: number }>("PRAGMA user_version");
  return versionRow?.user_version ?? 0;
}

export async function initBundle(db: SQLiteDatabase) {
  const currentSchemaVersion = await readUserVersion(db);
  if (currentSchemaVersion !== SUPPORTED_BUNDLE_FORMAT) {
    throw Object.assign(
      new Error(`unsupported bundle format: ${currentSchemaVersion ?? "unknown"}`),
      { name: UNSUPPORTED_FORMAT_ERROR }
    );
  }
  await db.execAsync("PRAGMA query_only = ON");
}
