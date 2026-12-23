import type { SQLiteDatabase } from "expo-sqlite";

import { BUNDLE_VERSION } from "@/db/bundle-version";

const SUPPORTED_BUNDLE_FORMAT = 1; // must match BUNDLE_FORMAT_VERSION (PRAGMA user_version)

export const BUNDLE_ASSET = require("@/assets/puzzle_bundle.db");
export const BUNDLE_DB_NAME = `puzzles_v${BUNDLE_VERSION}.db`;
export const UNSUPPORTED_FORMAT_ERROR = "UnsupportedBundleFormatError";

export async function initBundle(db: SQLiteDatabase) {
    const bundle_format = await readUserVersion(db);
    if (bundle_format !== SUPPORTED_BUNDLE_FORMAT) {
        throw Object.assign(
            new Error(`unsupported bundle format: ${bundle_format}`),
            { name: UNSUPPORTED_FORMAT_ERROR }
        );
    }
    await db.execAsync("PRAGMA query_only = ON");
}

async function readUserVersion(db: SQLiteDatabase) {
    const versionRow = await db.getFirstAsync<{ user_version: number }>("PRAGMA user_version");
    return versionRow?.user_version ?? 0;
}
