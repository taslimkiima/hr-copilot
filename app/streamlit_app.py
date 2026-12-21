"""HR Copilot demo UI.

    streamlit run app/streamlit_app.py

With Claude API credentials (`ant auth login` or ANTHROPIC_API_KEY) it answers with citations;
without them it still shows the Pasal that retrieval finds.
"""

from pathlib import Path
import sys

import anthropic
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hrcopilot.generate import MissingCredentials, answer, load_doc_meta, with_hierarchy_context  # noqa: E402
from hrcopilot.pipeline import retrieve  # noqa: E402
from hrcopilot.retrieve import connect  # noqa: E402

EXAMPLES = [
    "Berapa lama maksimal kontrak PKWT dan berapa kali boleh diperpanjang?",
    "Berapa jam maksimal lembur per hari dan per minggu?",
    "Apa hak karyawan yang resign atas kemauan sendiri?",
    "Bagaimana rumus penyesuaian upah minimum?",
    "Kapan paling lambat THR keagamaan harus dibayarkan?",
]

st.set_page_config(page_title="HR Copilot", page_icon="⚖️", layout="wide")
st.title("HR Copilot")
st.caption("Tanya jawab peraturan ketenagakerjaan Indonesia dengan sitasi Pasal · "
           "Korpus: UU 27/2026, PP 35/2021, PP 36/2021, PP 51/2023, PP 49/2025, PP 37/2021 · Bukan nasihat hukum.")


@st.cache_resource
def get_conn():
    return connect()


with st.sidebar:
    st.subheader("Contoh pertanyaan")
    for ex in EXAMPLES:
        if st.button(ex, use_container_width=True):
            st.session_state["question"] = ex
    k = st.slider("Jumlah Pasal untuk konteks", 4, 12, 8)
    use_llm = st.toggle("Jawab dengan Claude", value=True,
                        help="Matikan untuk hanya menampilkan Pasal hasil pencarian (tanpa biaya API).")

question = st.text_input("Pertanyaan", key="question", placeholder="Contoh: berapa hari cuti tahunan?")
if not question:
    st.stop()

conn = get_conn()
with st.spinner("Mencari Pasal yang relevan..."):
    hits = with_hierarchy_context(conn, retrieve(conn, question, k=k, min_uu=2))

if use_llm:
    try:
        with st.spinner("Menyusun jawaban..."):
            result = answer(question, hits, load_doc_meta(conn))
        st.markdown(result.text)
        if result.citations:
            st.markdown("**Kutipan**")
            for c in result.citations:
                st.markdown(f"**[{c.number}] {c.title}** — _{' '.join(c.cited_text.split())}_")
        if result.usage:
            st.caption(f"{result.model} · {result.usage['input_tokens']} input / "
                       f"{result.usage['output_tokens']} output tokens")
    except (MissingCredentials, anthropic.AuthenticationError):
        st.warning("Kredensial Claude API belum ada. Jalankan `ant auth login` atau set ANTHROPIC_API_KEY, "
                   "atau matikan *Jawab dengan Claude* untuk melihat hasil pencarian saja.")
    except anthropic.APIError as e:
        st.error(f"Claude API error: {e}")

st.divider()
st.subheader("Pasal yang ditemukan")
for i, h in enumerate(hits, 1):
    label = f"{i}. {h.citation}"
    if "hierarchy" in h.ranks:
        label += "  · ditambahkan untuk aturan hierarki"
    with st.expander(label):
        st.caption(f"{h.context} · hlm. {h.page_start}")
        if h.amendment_instruction:
            st.info(h.amendment_instruction)
        st.text(h.text)
