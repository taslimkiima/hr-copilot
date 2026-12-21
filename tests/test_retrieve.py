from hrcopilot.retrieve import Hit, expand_query, keyword_query


def test_expand_query_adds_full_terms_once():
    q = expand_query("berapa lama kontrak PKWT?")
    assert q.count("perjanjian kerja waktu tertentu") == 1  # "kontrak" and "PKWT" map to the same term


def test_expand_query_leaves_plain_questions_alone():
    assert expand_query("apa itu upah minimum?") == "apa itu upah minimum?"


def test_keyword_query_drops_stopwords():
    assert keyword_query("Berapa lama PKWT boleh diperpanjang?") == "pkwt | diperpanjang"
    assert keyword_query("apa yang itu?") is None


def test_citation_format():
    hit = Hit("x", "pp-35-2021", "penjelasan", "15", "", "", 1, 1, None, 0.0)
    assert hit.citation == "PP 35/2021 Penjelasan Pasal 15"
