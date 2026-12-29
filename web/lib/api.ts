export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
// Static demo (e.g. on Vercel): results for a fixed question list, precomputed by scripts/build_demo.py.
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";
export const REPO_URL = "https://github.com/taslimkiima/hr-copilot";

export type Source = {
  citation: string;
  context: string;
  text: string;
  page_start: number;
  amendment_instruction: string | null;
  added_for_hierarchy: boolean;
};

export type Citation = { number: number; title: string; cited_text: string };

export type AskResponse = {
  question: string;
  answer: string | null;
  citations: Citation[];
  sources: Source[];
  notice: string | null;
  model: string | null;
  usage: { input_tokens?: number; output_tokens?: number };
  seconds: number;
};

export type DemoQuestion = { id: string; question: string };
export type Group = { topic: string; questions: DemoQuestion[] };
export type Meta = { examples: string[]; corpus: string[]; groups?: Group[]; withAnswers?: boolean };

/** Thrown in demo mode for a question that has no precomputed result. */
export class NotInDemo extends Error {
  constructor(public suggestions: string[]) {
    super("Pertanyaan ini tidak ada di versi demo.");
  }
}

const normalize = (s: string) => s.toLowerCase().replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim();

let demoIndex: Promise<{ corpus: string[]; with_answers: boolean; groups: Group[] }> | null = null;
function loadDemoIndex() {
  demoIndex ??= fetch("/demo/questions.json").then((r) => {
    if (!r.ok) throw new Error("Data demo tidak ditemukan.");
    return r.json();
  });
  return demoIndex;
}

export async function getMeta(): Promise<Meta> {
  if (DEMO) {
    const idx = await loadDemoIndex();
    return {
      corpus: idx.corpus,
      groups: idx.groups,
      withAnswers: idx.with_answers,
      examples: idx.groups.flatMap((g) => g.questions.map((q) => q.question)),
    };
  }
  const r = await fetch(`${API_URL}/api/meta`);
  if (!r.ok) throw new Error(`API ${r.status}`);
  return r.json();
}

// Question words that every demo question shares; they say nothing about the topic.
const COMMON = new Set(["berapa", "apakah", "bagaimana", "kapan", "siapa", "yang", "untuk", "dengan", "dalam",
  "boleh", "bisa", "harus", "wajib", "saja", "karyawan", "pekerja", "perusahaan"]);
const keywords = (s: string) => new Set(normalize(s).split(" ").filter((w) => w.length > 2 && !COMMON.has(w)));

function suggest(question: string, all: DemoQuestion[]): string[] {
  const words = keywords(question);
  return all
    .map((q) => ({ q: q.question, score: [...keywords(q.question)].filter((w) => words.has(w)).length }))
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, 3)
    .map((x) => x.q);
}

export async function ask(question: string, k: number, useLlm: boolean): Promise<AskResponse> {
  if (DEMO) {
    const idx = await loadDemoIndex();
    const all = idx.groups.flatMap((g) => g.questions);
    const hit = all.find((q) => normalize(q.question) === normalize(question));
    if (!hit) throw new NotInDemo(suggest(question, all));
    const r = await fetch(`/demo/${hit.id}.json`);
    if (!r.ok) throw new Error("Data demo tidak ditemukan.");
    return r.json();
  }
  const r = await fetch(`${API_URL}/api/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, k, use_llm: useLlm }),
  });
  if (!r.ok) {
    const detail = await r.json().catch(() => null);
    throw new Error(typeof detail?.detail === "string" ? detail.detail : `Server error ${r.status}`);
  }
  return r.json();
}
