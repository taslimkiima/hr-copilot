"""Vector, keyword and hybrid retrieval over the chunks table.

Hybrid search fuses the two ranked lists with Reciprocal Rank Fusion:
score(d) = sum over lists of 1 / (k + rank(d)). RRF needs no score calibration
between cosine similarity and ts_rank, which live on different scales.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

import psycopg
from pgvector.psycopg import register_vector

from .config import DATABASE_URL
from .embed import embed_queries

# Function words that would make an OR keyword query match almost every chunk.
STOPWORDS = set("""
ada adalah agar akan apa apabila apakah atas atau bagaimana bagi bahwa banyak beberapa berapa
bila boleh bisa dalam dan dapat dari dengan di hal harus ini itu jika juga kami kapan karena
ke kepada ketika kita lain lama maka masih mana mengenai menurut mereka nya oleh pada para
saat saja sampai saya secara sebagai sebagaimana sedang sehingga sejak selama seorang sesuai
setelah siapa suatu sudah supaya tentang terhadap tersebut tidak untuk wajib yaitu yang
""".split())

RRF_K = 60

# HR staff ask with acronyms and everyday words; the regulations do not always use them.
# UU 27/2026 never writes "PKWT", only "Perjanjian Kerja waktu tertentu", so a question about
# "PKWT" missed its Pasal 82 until the question was expanded with the full term.
GLOSSARY = {
    "pkwt": "perjanjian kerja waktu tertentu",
    "pkwtt": "perjanjian kerja waktu tidak tertentu",
    "phk": "pemutusan hubungan kerja",
    "jkp": "jaminan kehilangan pekerjaan",
    "jht": "jaminan hari tua",
    "jkk": "jaminan kecelakaan kerja",
    "jkm": "jaminan kematian",
    "jp": "jaminan pensiun",
    "ump": "upah minimum provinsi",
    "umk": "upah minimum kabupaten/kota",
    "k3": "keselamatan dan kesehatan kerja",
    "thr": "tunjangan hari raya keagamaan",
    "tka": "tenaga kerja asing",
    "outsourcing": "alih daya",
    "kontrak": "perjanjian kerja waktu tertentu",
    "karyawan": "pekerja/buruh",
    "pegawai": "pekerja/buruh",
    "perusahaan": "pengusaha pemberi kerja",
    "gaji": "upah",
    "cuti": "cuti istirahat",
    "pesangon": "uang pesangon pemutusan hubungan kerja",
    "resign": "mengundurkan diri",
}


def expand_query(question: str) -> str:
    """Append the full terms for any acronyms or everyday words found in the question."""
    words = re.findall(r"[a-z0-9]+", question.lower())
    extra = list(dict.fromkeys(GLOSSARY[w] for w in words if w in GLOSSARY))
    return f"{question} ({'; '.join(extra)})" if extra else question


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    section: str
    pasal: str | None
    context: str
    text: str
    page_start: int
    page_end: int
    amendment_instruction: str | None
    score: float
    ranks: dict = field(default_factory=dict)  # rank in each source list, 1-based

    @property
    def citation(self) -> str:
        doc = self.doc_id.upper().replace("-", " ", 1).replace("-", "/")  # 'pp-35-2021' -> 'PP 35/2021'
        where = f"Pasal {self.pasal}" if self.pasal else "Pembukaan"
        if self.section == "penjelasan":
            where = f"Penjelasan {where}"
        return f"{doc} {where}"


def connect() -> psycopg.Connection:
    conn = psycopg.connect(DATABASE_URL)
    register_vector(conn)
    return conn


def _filters(in_force_only: bool, sections: tuple[str, ...],
             doc_types: tuple[str, ...] | None = None) -> tuple[str, list]:
    # Preambles and general elucidations ("Penjelasan Umum") belong to no Pasal. They are long,
    # mention nearly every topic, and crowded out the specific Pasal that answer a question.
    sql = " AND c.pasal IS NOT NULL AND c.section = ANY(%s)"
    params: list = [list(sections)]
    if in_force_only:
        # In force: the regulation is not revoked, and no later amendment restated this Pasal.
        sql += " AND d.status = 'berlaku' AND c.superseded_by IS NULL"
    if doc_types:
        sql += " AND d.type = ANY(%s)"
        params.append(list(doc_types))
    return sql, params


_COLUMNS = """c.chunk_id, c.doc_id, c.section, c.pasal, c.context, c.text,
              c.page_start, c.page_end, c.amendment_instruction"""


def _row_to_hit(row, score: float, source: str, rank: int) -> Hit:
    return Hit(*row, score=score, ranks={source: rank})


def keyword_query(question: str) -> str | None:
    """'Berapa lama PKWT boleh diperpanjang?' -> 'lama | pkwt | diperpanjang' (stemmed by Postgres)."""
    tokens = [t for t in re.findall(r"[a-z0-9]+", question.lower()) if t not in STOPWORDS and len(t) > 1]
    return " | ".join(dict.fromkeys(tokens)) or None


def vector_search(conn, question: str, k: int = 20, in_force_only: bool = True,
                  sections: tuple[str, ...] = ("batang_tubuh", "penjelasan"), expand: bool = True,
                  doc_types: tuple[str, ...] | None = None) -> list[Hit]:
    if expand:
        question = expand_query(question)
    qvec = embed_queries([question])[0]
    where, params = _filters(in_force_only, sections, doc_types)
    rows = conn.execute(
        f"""SELECT {_COLUMNS}, 1 - (c.embedding <=> %s) AS sim
            FROM chunks c JOIN documents d ON d.id = c.doc_id
            WHERE c.embedding IS NOT NULL {where}
            ORDER BY c.embedding <=> %s LIMIT %s""",
        [qvec, *params, qvec, k],
    ).fetchall()
    return [_row_to_hit(r[:-1], float(r[-1]), "vector", i) for i, r in enumerate(rows, 1)]


def keyword_search(conn, question: str, k: int = 20, in_force_only: bool = True,
                   sections: tuple[str, ...] = ("batang_tubuh", "penjelasan"), expand: bool = True,
                   norm: int = 0) -> list[Hit]:
    """`norm` is ts_rank_cd's normalization bitmask; e.g. 1 divides by 1 + log(length), 2 by length."""
    q = keyword_query(expand_query(question) if expand else question)
    if not q:
        return []
    where, params = _filters(in_force_only, sections)
    rows = conn.execute(
        f"""SELECT {_COLUMNS}, ts_rank_cd(c.tsv, query, %s) AS rank
            FROM chunks c JOIN documents d ON d.id = c.doc_id,
                 to_tsquery('indonesian', %s) AS query
            WHERE c.tsv @@ query {where}
            ORDER BY rank DESC LIMIT %s""",
        [norm, q, *params, k],
    ).fetchall()
    return [_row_to_hit(r[:-1], float(r[-1]), "keyword", i) for i, r in enumerate(rows, 1)]


def hybrid_search(conn, question: str, k: int = 10, candidates: int = 40, in_force_only: bool = True,
                  sections: tuple[str, ...] = ("batang_tubuh", "penjelasan"), expand: bool = True,
                  expand_vector: bool = False, norm: int = 0,
                  weights: dict[str, float] | None = None) -> list[Hit]:
    """Fuse vector and keyword results with weighted RRF.

    `expand` adds glossary terms to the keyword query; `expand_vector` also to the embedded query.
    """
    weights = weights or {"vector": 1.0, "keyword": 1.0}
    fused: dict[str, Hit] = {}
    for hits in (vector_search(conn, question, candidates, in_force_only, sections, expand=expand and expand_vector),
                 keyword_search(conn, question, candidates, in_force_only, sections, expand=expand, norm=norm)):
        for hit in hits:
            (source, rank), = hit.ranks.items()
            if hit.chunk_id in fused:
                fused[hit.chunk_id].ranks[source] = rank
            else:
                fused[hit.chunk_id] = Hit(**{**hit.__dict__, "ranks": {source: rank}, "score": 0.0})
    for hit in fused.values():
        hit.score = sum(weights[s] / (RRF_K + r) for s, r in hit.ranks.items())
    return sorted(fused.values(), key=lambda h: h.score, reverse=True)[:k]


SEARCHERS = {"vector": vector_search, "keyword": keyword_search, "hybrid": hybrid_search}
