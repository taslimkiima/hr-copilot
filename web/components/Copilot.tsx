"use client";

import { useEffect, useRef, useState } from "react";
import AnswerText from "./AnswerText";
import { DEMO, NotInDemo, REPO_URL, ask, getMeta, type AskResponse, type Meta } from "@/lib/api";

function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(t);
  }, []);
  return <>{Math.floor((now - since) / 1000)} detik</>;
}

export default function Copilot() {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [apiDown, setApiDown] = useState(false);
  const [question, setQuestion] = useState("");
  const [k, setK] = useState(8);
  const [useLlm, setUseLlm] = useState(true);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [result, setResult] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [highlight, setHighlight] = useState<number | null>(null);
  const citeRefs = useRef<Record<number, HTMLLIElement | null>>({});

  useEffect(() => {
    getMeta().then(setMeta).catch(() => setApiDown(true));
  }, []);

  const loading = startedAt !== null;

  async function submit(q: string) {
    const text = q.trim();
    if (text.length < 3 || loading) return;
    setQuestion(text);
    setError(null);
    setSuggestions([]);
    setResult(null);
    setStartedAt(Date.now());
    try {
      setResult(await ask(text, k, useLlm));
      setApiDown(false);
    } catch (e) {
      if (e instanceof NotInDemo) {
        setError("Versi online ini hanya berisi pertanyaan contoh di bawah. Pertanyaan bebas bisa dicoba dengan menjalankan proyeknya secara lokal.");
        setSuggestions(e.suggestions);
        return;
      }
      setError(e instanceof TypeError ? "API tidak dapat dihubungi. Pastikan server FastAPI berjalan." : String((e as Error).message));
    } finally {
      setStartedAt(null);
    }
  }

  function showCitation(n: number) {
    setHighlight(n);
    citeRefs.current[n]?.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  return (
    <div className="mx-auto w-full max-w-5xl px-5 py-10">
      <header className="mb-8">
        <div className="flex items-center justify-between">
          <p className="text-sm font-medium uppercase tracking-wide text-teal-700 dark:text-teal-400">HR Copilot</p>
          <a href={REPO_URL} target="_blank" rel="noreferrer"
            className="text-sm text-zinc-600 underline-offset-4 hover:text-teal-800 hover:underline dark:text-zinc-400 dark:hover:text-teal-300">
            Kode dan evaluasi di GitHub →
          </a>
        </div>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight">Tanya peraturan ketenagakerjaan, dapat jawaban bersumber Pasal.</h1>
        <p className="mt-2 max-w-3xl text-zinc-600 dark:text-zinc-400">
          Jawaban hanya dari teks peraturan yang berlaku, dengan kutipan ke Pasal dan ayatnya. Jika PP bertentangan
          dengan UU 27/2026, yang dipakai UU.
        </p>
        {meta && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {meta.corpus.map((c) => (
              <span key={c} className="rounded-full border border-zinc-300 px-2.5 py-0.5 text-xs text-zinc-600 dark:border-zinc-700 dark:text-zinc-400">
                {c}
              </span>
            ))}
          </div>
        )}
      </header>

      {DEMO && (
        <div className="mb-6 rounded-lg border border-zinc-200 bg-zinc-50 p-3 text-sm text-zinc-700 dark:border-zinc-800 dark:bg-zinc-900 dark:text-zinc-300">
          Ini versi demo. Hasil pencarian untuk {meta ? meta.examples.length : "sejumlah"} pertanyaan contoh sudah dihitung
          sebelumnya dengan sistem yang sama (pencarian vektor, reranker, aturan hierarki UU dan PP), karena backend-nya
          terlalu berat untuk hosting gratis. Pilih pertanyaan di bawah. Untuk pertanyaan bebas dan jawaban tertulis,
          jalankan proyeknya secara lokal; caranya ada di README.
        </div>
      )}

      {apiDown && !DEMO && (
        <div className="mb-6 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200">
          API belum berjalan. Jalankan <code className="font-mono">uvicorn api.main:app --port 8000</code> dari folder proyek.
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(question);
        }}
        className="rounded-xl border border-zinc-200 bg-white p-4 shadow-sm dark:border-zinc-800 dark:bg-zinc-900"
      >
        <label htmlFor="q" className="sr-only">Pertanyaan</label>
        <textarea
          id="q"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit(question);
            }
          }}
          rows={2}
          maxLength={500}
          placeholder="Contoh: berapa hari cuti tahunan karyawan?"
          className="w-full resize-none bg-transparent text-lg outline-none placeholder:text-zinc-400"
        />
        <div className="mt-3 flex flex-wrap items-center gap-4 border-t border-zinc-100 pt-3 text-sm dark:border-zinc-800">
          {!DEMO && (<>
          <label className="flex items-center gap-2 text-zinc-600 dark:text-zinc-400">
            Pasal untuk konteks
            <select value={k} onChange={(e) => setK(Number(e.target.value))}
              className="rounded border border-zinc-300 bg-transparent px-1.5 py-0.5 dark:border-zinc-700">
              {[4, 6, 8, 10, 12].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </label>
          <label className="flex items-center gap-2 text-zinc-600 dark:text-zinc-400">
            <input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} className="accent-teal-700" />
            Jawab dengan Claude
          </label>
          </>)}
          <button type="submit" disabled={loading || question.trim().length < 3}
            className="ml-auto rounded-lg bg-teal-700 px-4 py-2 font-medium text-white hover:bg-teal-800 disabled:cursor-not-allowed disabled:opacity-50">
            {loading ? "Memproses…" : "Tanya"}
          </button>
        </div>
      </form>

      {meta && !DEMO && !result && !loading && (
        <div className="mt-4 flex flex-wrap gap-2">
          {meta.examples.map((ex) => (
            <button key={ex} type="button" onClick={() => submit(ex)}
              className="rounded-full border border-zinc-300 px-3 py-1 text-left text-sm text-zinc-700 hover:border-teal-600 hover:text-teal-800 dark:border-zinc-700 dark:text-zinc-300 dark:hover:text-teal-300">
              {ex}
            </button>
          ))}
        </div>
      )}

      {loading && startedAt && (
        <div className="mt-8 animate-pulse text-zinc-600 dark:text-zinc-400" aria-live="polite">
          Mencari Pasal dan menyusun jawaban… <Elapsed since={startedAt} />
          {!DEMO && <p className="text-sm">Pertanyaan pertama setelah server menyala bisa sampai 30 detik karena model sedang dimuat.</p>}
        </div>
      )}

      {error && (
        <div className="mt-8 rounded-lg border border-red-300 bg-red-50 p-3 text-red-800 dark:border-red-900 dark:bg-red-950/50 dark:text-red-200">
          {error}
          {suggestions.length > 0 && (
            <div className="mt-3">
              <p className="text-sm">Pertanyaan serupa yang tersedia:</p>
              <ul className="mt-1 space-y-1">
                {suggestions.map((sug) => (
                  <li key={sug}>
                    <button type="button" onClick={() => submit(sug)} className="text-left text-sm underline underline-offset-2 hover:text-red-950 dark:hover:text-white">
                      {sug}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {result && (
        <div className="mt-8 grid gap-8 lg:grid-cols-[3fr_2fr]">
          <section aria-labelledby="jawaban">
            <h2 id="jawaban" className="mb-3 text-lg font-semibold">Jawaban</h2>
            {result.notice && (
              <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                {result.notice}
              </div>
            )}
            {result.answer ? (
              <AnswerText text={result.answer} onCite={showCitation} />
            ) : (
              !result.notice && (
                <p className="text-zinc-600 dark:text-zinc-400">
                  {DEMO
                    ? "Versi demo menampilkan Pasal hasil pencarian. Saat dijalankan dengan Claude API, jawaban tertulis disusun dari Pasal-Pasal ini dengan kutipan [n] ke teks aslinya."
                    : "Mode pencarian saja: lihat Pasal di samping."}
                </p>
              )
            )}

            {result.citations.length > 0 && (
              <>
                <h3 className="mb-2 mt-6 text-sm font-semibold uppercase tracking-wide text-zinc-500">Kutipan</h3>
                <ol className="space-y-2">
                  {result.citations.map((c) => (
                    <li key={c.number} ref={(el) => { citeRefs.current[c.number] = el; }}
                      className={`rounded-lg border p-3 text-sm transition-colors ${highlight === c.number ? "border-teal-500 bg-teal-50 dark:bg-teal-950/40" : "border-zinc-200 dark:border-zinc-800"}`}>
                      <span className="font-semibold">[{c.number}] {c.title}</span>
                      <blockquote className="mt-1 border-l-2 border-zinc-300 pl-3 italic text-zinc-700 dark:border-zinc-700 dark:text-zinc-300">
                        {c.cited_text}
                      </blockquote>
                    </li>
                  ))}
                </ol>
              </>
            )}
            <p className="mt-6 text-xs text-zinc-500">
              {DEMO ? `Dihitung sebelumnya; waktu proses asli ${result.seconds} detik` : `${result.seconds} detik`}{result.model && ` · ${result.model}`}
              {result.usage.input_tokens !== undefined && ` · ${result.usage.input_tokens} input / ${result.usage.output_tokens} output token`}
              {" · "}Bukan nasihat hukum; periksa teks resmi peraturan.
            </p>
          </section>

          <section aria-labelledby="sumber">
            <h2 id="sumber" className="mb-3 text-lg font-semibold">Pasal yang ditemukan</h2>
            <ul className="space-y-2">
              {result.sources.map((s, i) => (
                <li key={`${s.citation}-${i}`}>
                  <details className="group rounded-lg border border-zinc-200 dark:border-zinc-800">
                    <summary className="cursor-pointer list-none p-3 text-sm">
                      <span className="font-medium">{i + 1}. {s.citation}</span>
                      {s.added_for_hierarchy && (
                        <span className="ml-2 rounded bg-indigo-100 px-1.5 py-0.5 text-xs text-indigo-800 dark:bg-indigo-950 dark:text-indigo-200">
                          aturan hierarki
                        </span>
                      )}
                      <span className="block text-xs text-zinc-500">hlm. {s.page_start}</span>
                    </summary>
                    <div className="border-t border-zinc-200 p-3 text-sm dark:border-zinc-800">
                      <p className="mb-2 text-xs text-zinc-500">{s.context}</p>
                      {s.amendment_instruction && (
                        <p className="mb-2 rounded bg-zinc-100 p-2 text-xs dark:bg-zinc-800">{s.amendment_instruction}</p>
                      )}
                      <p className="whitespace-pre-line text-zinc-700 dark:text-zinc-300">{s.text}</p>
                    </div>
                  </details>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {DEMO && meta?.groups && !loading && (
        <section aria-labelledby="contoh" className="mt-10">
          <h2 id="contoh" className="mb-3 text-lg font-semibold">{result ? "Coba pertanyaan lain" : "Pertanyaan contoh"}</h2>
          <div className="grid gap-3 md:grid-cols-2">
            {meta.groups.map((g, gi) => (
              <details key={g.topic} open={!result && gi < 2} className="rounded-lg border border-zinc-200 dark:border-zinc-800">
                <summary className="cursor-pointer p-3 text-sm font-medium">
                  {g.topic} <span className="font-normal text-zinc-500">({g.questions.length})</span>
                </summary>
                <ul className="space-y-1 border-t border-zinc-200 p-3 dark:border-zinc-800">
                  {g.questions.map((q) => (
                    <li key={q.id}>
                      <button type="button" onClick={() => { submit(q.question); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                        className="text-left text-sm text-zinc-700 hover:text-teal-800 hover:underline dark:text-zinc-300 dark:hover:text-teal-300">
                        {q.question}
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
