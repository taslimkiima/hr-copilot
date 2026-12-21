export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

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

export type Meta = { examples: string[]; corpus: string[] };

export async function getMeta(): Promise<Meta> {
  const r = await fetch(`${API_URL}/api/meta`);
  if (!r.ok) throw new Error(`API ${r.status}`);
  return r.json();
}

export async function ask(question: string, k: number, useLlm: boolean): Promise<AskResponse> {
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
