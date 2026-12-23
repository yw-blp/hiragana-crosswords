import type { SQLiteDatabase } from "expo-sqlite";

export const LATEST_LAYOUT_VERSION = 1;

export type Direction = "across" | "down";

export type PuzzleWordV1 = {
    id: number; // Opaque positive identifier within the puzzle; never interpret or display it.
    direction: Direction;
    row: number;
    col: number;
    length: number;
    answer: string;
    clue: string;
};

export type PuzzleLayoutV1 = {
    version: 1;
    date: string;
    seed: number;
    width: number;
    height: number;
    words: PuzzleWordV1[];
};

// Widen to a union (e.g. PuzzleLayoutV1 | PuzzleLayoutV2) when a new schema ships.
export type PuzzleLayout = PuzzleLayoutV1;

export type Puzzle = {
    date: string;
    hash: string; // Raw 64-char lowercase hex SHA-256 of the stored layout text; never re-derived from JSON.
    layout: PuzzleLayout;
};

export type PuzzleDateRange = {
    minDate: string;
    maxDate: string;
};

export type DateRangeStatus =
| "in_range"
| "before_range"
| "after_range";

export type DecodeResult =
| { status: "ok"; layout: PuzzleLayout }
| { status: "unsupported_version"; version: number }
| { status: "invalid"; reason: string };

export type PuzzleLookup =
| { status: "ok"; puzzle: Puzzle }
| { status: "unsupported_version"; date: string; version: number; hash: string }
| { status: "invalid"; date: string; reason: string }
| { status: "before_range"; date: string; range: PuzzleDateRange }
| { status: "after_range"; date: string; range: PuzzleDateRange }
| { status: "missing"; date: string; range: PuzzleDateRange }
| { status: "no_range" };

type RawPuzzleRow = {
    hash: string;
    layout: string;
};

type RawDateRangeRow = {
    min_date: string | null;
    max_date: string | null;
};

const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;

export function getTodayUtcDate(now: Date = new Date()): string {
    return now.toISOString().slice(0, 10);
}

export function isIsoDate(value: unknown): value is string {
    if (typeof value !== "string" || !ISO_DATE_RE.test(value)) {
        return false;
    }
    const parsed = new Date(`${value}T00:00:00Z`);
    return (
        !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
    );
}

export function checkDateInRange(
    date: string,
    range: PuzzleDateRange
): DateRangeStatus {
    if (date < range.minDate) return "before_range";
    if (date > range.maxDate) return "after_range";
    return "in_range";
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isInt(value: unknown): value is number {
    return typeof value === "number" && Number.isInteger(value);
}

function isPositiveInt(value: unknown): value is number {
    return isInt(value) && value >= 1;
}

function isString(value: unknown): value is string {
  return typeof value === "string";
}

function decodeWordV1(value: unknown): PuzzleWordV1 | null {
    if (!isRecord(value)) return null;
    const { id, direction, row, col, length, answer, clue } = value;
    if (
        !isPositiveInt(id) ||
        !(direction === "across" || direction === "down") ||
        !(isInt(row) && row >= 0) ||
        !(isInt(col) && col >= 0) ||
        !(isInt(length) && length >= 2) ||
        !(isString(answer) && answer.length === length) ||
        !isString(clue)
    ) {
        return null;
    }
    return { id, direction, row, col, length, answer, clue };
}

function decodeLayoutV1(raw: Record<string, unknown>): DecodeResult {
    const { date, seed, width, height, words } = raw;
    if (
        !isIsoDate(date) ||
        !isInt(seed) ||
        !isPositiveInt(width) ||
        !isPositiveInt(height) ||
        !Array.isArray(words)
    ) {
        return { status: "invalid", reason: "Layout v1 is missing required fields" };
    }
    
    const decodedWords: PuzzleWordV1[] = [];
    for (const word of words) {
        const decodedWord = decodeWordV1(word);
        if (decodedWord === null) {
            return { status: "invalid", reason: "Layout v1 contains an invalid word entry" };
        }
        decodedWords.push(decodedWord);
    }
    
    return {
        status: "ok",
        layout: { version: 1, date, seed, width, height, words: decodedWords },
    };
}

/**
* Decodes raw JSON text from `puzzles.layout` according to its own `version`
* field. Never throws on malformed JSON or unsupported future versions.
*/
export function decodeLayout(rawLayout: string): DecodeResult {
    let parsed: unknown;
    try {
        parsed = JSON.parse(rawLayout);
    } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        return { status: "invalid", reason: `Layout is not valid JSON (${message})` };
    }
    
    if (!isRecord(parsed)) {
        return { status: "invalid", reason: "Layout is not a JSON object" };
    }
    
    const version = parsed.version;
    if (!isPositiveInt(version)) {
        return { status: "invalid", reason: "Layout is missing a positive integer version" };
    }
    
    switch (version) {
        case 1:
            return decodeLayoutV1(parsed);
        default:
            return { status: "unsupported_version", version };
    }
}

export async function getPuzzleDateRange(
    db: SQLiteDatabase
): Promise<PuzzleDateRange | null> {
    const row = await db.getFirstAsync<RawDateRangeRow>(
        "SELECT MIN(date) AS min_date, MAX(date) AS max_date FROM puzzles"
    );
    if (!row || row.min_date === null || row.max_date === null) {
        return null;
    }
    return { minDate: row.min_date, maxDate: row.max_date };
}

export async function getPuzzle(
    db: SQLiteDatabase,
    date: string
): Promise<PuzzleLookup> {
    if (!isIsoDate(date)) {
        return { status: "invalid", date, reason: "Expected a YYYY-MM-DD UTC date" };
    }
    
    const row = await db.getFirstAsync<RawPuzzleRow>(
        "SELECT layout, hash FROM puzzles WHERE date = ?",
        date
    );
    
    if (!row) {
        const range = await getPuzzleDateRange(db);
        if (!range) {
            return { status: "no_range" };
        }
        const rangeStatus = checkDateInRange(date, range);
        switch (rangeStatus) {
            case "in_range":
                return { status: "missing", date, range };
            case "before_range":
                return { status: "before_range", date, range };
            case "after_range":
                return { status: "after_range", date, range };
        }
    }
    
    const decoded = decodeLayout(row.layout);
    if (decoded.status === "unsupported_version") {
        return {
            status: "unsupported_version",
            date,
            version: decoded.version,
            hash: row.hash,
        };
    }
    if (decoded.status === "invalid") {
        return { status: "invalid", date, reason: decoded.reason };
    }
    if (decoded.layout.date !== date) {
        return {
            status: "invalid",
            date,
            reason: `Layout date ${decoded.layout.date} does not match row date ${date}`,
        };
    }
    
    return {
        status: "ok",
        puzzle: { date, hash: row.hash, layout: decoded.layout },
    };
}

export function getTodayPuzzle(
    db: SQLiteDatabase,
    now: Date = new Date()
): Promise<PuzzleLookup> {
    return getPuzzle(db, getTodayUtcDate(now));
}