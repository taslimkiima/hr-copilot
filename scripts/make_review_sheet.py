"""Write data/eval/review.md: each eval question with its reference answer and the source Pasal text,
so a person can check the answer key against the PDFs and set `verified: true` in questions.yaml."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    items = yaml.safe_load((ROOT / "data/eval/questions.yaml").read_text(encoding="utf-8"))["items"]
    chunks: dict[str, list[dict]] = {}
    for line in (ROOT / "data/processed/chunks.jsonl").open(encoding="utf-8"):
        c = json.loads(line)
        if c["section"] == "batang_tubuh" and c["pasal"]:
            chunks.setdefault(f"{c['doc_id']}#{c['pasal']}", []).append(c)

    out = ["# Lembar pemeriksaan set evaluasi", "",
           "Untuk setiap pertanyaan: buka PDF di halaman yang disebut, cek bahwa **jawaban kunci** sesuai teks",
           "Pasal, lalu ubah `verified: false` menjadi `verified: true` di `data/eval/questions.yaml`.",
           "Teks di bawah berasal dari OCR, jadi salah ketik kecil wajar; yang dicek adalah isinya.", ""]
    for it in items:
        out += [f"## {it['id']} · {it['category']}", "", f"**Pertanyaan:** {it['question']}", "",
                f"**Jawaban kunci:** {it['answer'].strip()}", ""]
        if not it["relevant"]:
            out += ["*Tidak ada Pasal sumber: sistem diharapkan menjawab bahwa informasinya tidak ada di korpus.*", ""]
        for ref in it["relevant"]:
            parts = chunks.get(ref, [])
            if not parts:
                out += [f"> ⚠️ {ref} tidak ditemukan di chunks.jsonl", ""]
                continue
            doc, pasal = ref.split("#")
            pdf = f"data/raw/{doc}.pdf"
            out += [f"**Sumber:** {doc.upper()} Pasal {pasal} — `{pdf}` halaman {parts[0]['page_start']}", ""]
            text = "\n".join(p["text"] for p in parts)
            out += ["> " + line for line in text.splitlines()] + [""]
        out += ["- [ ] sudah dicek", "", "---", ""]
    target = ROOT / "data/eval/review.md"
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {target.relative_to(ROOT)} ({len(items)} questions)")


if __name__ == "__main__":
    main()
