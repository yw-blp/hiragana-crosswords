import * as SQLite from "expo-sqlite";

const PROGRESS_DB_NAME = "progress.db";
const PROGRESS_SCHEMA_VERSION = 1;


export type ProgressRow = {
    puzzle_date: string;
    puzzle_hash: string; // first 16 hex chars of puzzles.hash when saved
    status: "in_progress" | "completed";
    state: string | null; // JSON {"row, col": "kana_char"}; null once completed
    updated_at: string;
    completed_at: string | null;
    on_time: 0 | 1 | null;
};

let dbPromise: Promise<SQLite.SQLiteDatabase> | null = null;

// Shared connection; the migration runs once per app launch.
export function getProgressDb() {
    dbPromise ??= initProgressDb().catch((error) => {
        dbPromise = null; // let next function call retry
        throw error;
    });
    return dbPromise;
}

async function readUserVersion(db: SQLite.SQLiteDatabase) {
    const versionRow = await db.getFirstAsync<{ user_version: number }>("PRAGMA user_version");
    return versionRow?.user_version ?? 0;
}

async function initProgressDb() {
    const db = await SQLite.openDatabaseAsync(PROGRESS_DB_NAME);
    await db.execAsync("PRAGMA journal_mode = WAL"); // can't run inside a transaction
    
    const currentSchemaVersion = await readUserVersion(db);
    if (currentSchemaVersion < 1) {
        await db.withTransactionAsync(async () => {
            await db.execAsync(`
        CREATE TABLE daily_progress (
          puzzle_date   TEXT PRIMARY KEY,
          puzzle_hash   TEXT NOT NULL,
          status        TEXT NOT NULL CHECK (status IN ('in_progress', 'completed')),
          state         TEXT,
          updated_at    TEXT NOT NULL,
          completed_at  TEXT,
          on_time       INTEGER CHECK (on_time IN (0, 1)),
          CHECK (
            (status = 'in_progress' AND state IS NOT NULL
               AND completed_at IS NULL AND on_time IS NULL)
            OR
            (status = 'completed' AND state IS NULL
               AND completed_at IS NOT NULL AND on_time IS NOT NULL)
          )
        );
        PRAGMA user_version = 1;
      `);
            });
        }
        // Later: if (currentSchemaVersion < 2) { ...migrate... }
        const migratedSchemaVersion = await readUserVersion(db);
        if (migratedSchemaVersion !== PROGRESS_SCHEMA_VERSION) {
            throw new Error(
                `progress.db is at schema ${migratedSchemaVersion}, app expects ${PROGRESS_SCHEMA_VERSION}`
            );
        }
        return db;
    }
    
    // Bundle stores a 64-char hash; progress keeps the first 16 only
    export const shortHash = (hash: string) => hash.slice(0, 16);
    
    // Call when opening a puzzle: a changed hash means the saved cells no longer fit
    // Completed rows are kept, as bundle-format.md says
    async function discardStaleProgress(date: string, hash: string) {
        const db = await getProgressDb();
        await db.runAsync(
            "DELETE FROM daily_progress WHERE puzzle_date = ? AND status = 'in_progress' AND puzzle_hash != ?",
            date,
            shortHash(hash)
        );
    }
    
    export async function getProgress(date: string, hash: string) {
        await discardStaleProgress(date, hash);
        const db = await getProgressDb();
        return db.getFirstAsync<ProgressRow>(
            "SELECT * FROM daily_progress WHERE puzzle_date = ?",
            date
        );
    }
    
    // A completed row is never overwritten, because of the WHERE on the upsert.
    export async function saveInProgress(
        date: string,
        hash: string,
        cells: Record<string, string>
    ) {
        const db = await getProgressDb();
        await db.runAsync(
            `INSERT INTO daily_progress (puzzle_date, puzzle_hash, status, state, updated_at)
     VALUES (?, ?, 'in_progress', ?, ?)
     ON CONFLICT(puzzle_date) DO UPDATE SET
       puzzle_hash = excluded.puzzle_hash,
       state = excluded.state,
       updated_at = excluded.updated_at
     WHERE daily_progress.status = 'in_progress'`,
            date,
            shortHash(hash),
            JSON.stringify(cells),
            new Date().toISOString()
        );
    }
    
    export async function markCompleted(date: string, hash: string) {
        const db = await getProgressDb();
        const now = new Date().toISOString();
        const onTime = now.slice(0, 10) === date ? 1 : 0;
        await db.runAsync(
            `INSERT INTO daily_progress (puzzle_date, puzzle_hash, status, state, updated_at, completed_at, on_time)
     VALUES (?, ?, 'completed', NULL, ?, ?, ?)
     ON CONFLICT(puzzle_date) DO UPDATE SET
       puzzle_hash = excluded.puzzle_hash,
       status = 'completed',
       state = NULL,
       updated_at = excluded.updated_at,
       completed_at = excluded.completed_at,
       on_time = excluded.on_time
     WHERE daily_progress.status = 'in_progress'`,
            date,
            shortHash(hash),
            now,
            now,
            onTime
        );
    }