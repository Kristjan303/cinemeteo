"""
Projekti teema: CineMeteo - Ilmast sõltuv meediaplaneerija
Fail: services/tmdb.py
Kirjeldus: TMDB API päringud meedia otsimiseks ja detailide laadimiseks.
Standard: PEP 257 docstringid, PEP 8 stiil.
"""

import datetime
import requests
from config import TMDB_API_KEY

BASE_URL = "https://api.themoviedb.org/3"
POSTER_BASE_URL = "https://image.tmdb.org/t/p/w500"

# Vahemälu žanrite nimede hoidmiseks
_GENRE_CACHE = {}


def lae_zanrid():
    """Pärib ja salvestab vahemällu TMDB filmi- ja seriaaližanrid."""
    global _GENRE_CACHE
    if _GENRE_CACHE:
        return _GENRE_CACHE

    if not TMDB_API_KEY or TMDB_API_KEY == "test_key":
        raise RuntimeError("TMDB_API_KEY puudub või on seadistamata (.env).")

    try:
        # Laeme nii filmide kui telesarjade žanrid
        for endpoint in ("genre/movie/list", "genre/tv/list"):
            res = requests.get(
                f"{BASE_URL}/{endpoint}",
                params={"api_key": TMDB_API_KEY, "language": "en-US"},
                timeout=5,
            )
            if res.status_code != 200:
                raise RuntimeError(f"TMDB API viga žanrite laadimisel (HTTP {res.status_code}).")
            for item in res.json().get("genres", []):
                _GENRE_CACHE[item["id"]] = item["name"]
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"TMDB päringu viga: {e}") from e

    return _GENRE_CACHE


def otsi_meediat_tmdb(paring: str):
    """Otsib TMDB-st filme ja sarju antud märksõna järgi.

    Parameetrid:
        paring (str): Otsitav tekst.

    Tagastab:
        list[dict]: Vormindatud nimekiri leitud teostest.
    """
    if not TMDB_API_KEY or TMDB_API_KEY == "test_key":
        raise RuntimeError("TMDB_API_KEY puudub või on seadistamata (.env).")
    if not paring.strip():
        return []

    zanrid = lae_zanrid()
    url = f"{BASE_URL}/search/multi"
    params = {
        "api_key": TMDB_API_KEY,
        "query": paring.strip(),
        "language": "en-US",
    }

    try:
        res = requests.get(url, params=params, timeout=5)
        if res.status_code != 200:
            raise RuntimeError(f"TMDB API viga (HTTP {res.status_code}).")

        tulemused = []
        for item in res.json().get("results", []):
            m_type = item.get("media_type")
            if m_type not in ("movie", "tv"):
                continue

            # Tuvastame anime žanri (ID 16 = Animation) ja päritolumaa järgi
            genre_ids = item.get("genre_ids", [])
            origin_country = item.get("origin_country", [])
            if 16 in genre_ids and ("JP" in origin_country or m_type == "tv"):
                tuvastatud_tyyp = "anime"
            elif m_type == "movie":
                tuvastatud_tyyp = "film"
            else:
                tuvastatud_tyyp = "sari"

            poster_path = item.get("poster_path")
            poster_url = f"{POSTER_BASE_URL}{poster_path}" if poster_path else None

            # Nimetame žanrid
            zanri_nimed = [zanrid[gid] for gid in genre_ids if gid in zanrid]

            tulemused.append({
                "tmdb_id": item.get("id"),
                "title": item.get("title") or item.get("name"),
                "media_type": tuvastatud_tyyp,
                "release_date": item.get("release_date") or item.get("first_air_date") or "Teadmata",
                "rating": round(item.get("vote_average", 0.0), 1),
                "overview": item.get("overview", "Sünopsis puudub."),
                "poster_url": poster_url,
                "genres": zanri_nimed[:3],
            })

        return tulemused
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"TMDB päringu viga: {e}") from e


def lae_sarja_struktuur_tmdb(tmdb_id: int):
    """Pärib sarja või anime hooajad ja osade arvu andmebaasi lisamiseks."""
    if not TMDB_API_KEY or TMDB_API_KEY == "test_key":
        raise RuntimeError("TMDB_API_KEY puudub või on seadistamata (.env).")

    url = f"{BASE_URL}/tv/{tmdb_id}"
    params = {"api_key": TMDB_API_KEY, "language": "en-US"}

    try:
        res = requests.get(url, params=params, timeout=5)
        if res.status_code != 200:
            raise RuntimeError(f"TMDB API viga (HTTP {res.status_code}).")

        data = res.json()
        hooajad = []
        for season in data.get("seasons", []):
            s_nr = season.get("season_number", 0)
            if s_nr > 0:  # Jätame eriosad (season 0) vahele
                hooajad.append({
                    "season_number": s_nr,
                    "title": season.get("name") or f"Hooaeg {s_nr}",
                    "episode_count": season.get("episode_count", 0),
                })
        return hooajad
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"TMDB päringu viga: {e}") from e


EMOTSIOONID = {
    "Rõõmus": [35, 12],
    "Põnevil": [28, 53],
    "Hubane": [16, 14, 10751],
    "Melanhoolne": [18, 10749],
    "Mõtlik": [878, 9648, 18],
    "Pingeline": [53, 80, 9648],
}


def soovita_meediat_tmdb(ilm: dict = None, emotsioonid: list = None, limit: int = 10):
    """Tagastab (selgitus, kuni 10 soovitust) ilma, kellaaja ja kuni 3 emotsiooni järgi."""
    if not TMDB_API_KEY or TMDB_API_KEY == "test_key":
        raise RuntimeError("TMDB_API_KEY puudub või on seadistamata (.env).")

    emotsioonid = (emotsioonid or [])[:3]
    tund = datetime.datetime.now().hour
    on_hilisõhtu = tund >= 22 or tund < 6

    cond = (ilm or {}).get("condition", "Clouds")
    temp = (ilm or {}).get("temp", 10.0)

    if cond in ("Rain", "Thunderstorm"):
        reegel = "Vihm/Äike"
        movie_g, tv_g = [9648, 53, 18, 16], [9648, 18, 16]
    elif cond == "Snow" or temp <= 0 or on_hilisõhtu:
        reegel = "Lumi/Pimedus"
        movie_g, tv_g = [14, 53, 80, 878], [10765, 80, 9648]
    elif cond == "Clear" or temp >= 22:
        reegel = "Päikesepaisteline/Kuum"
        movie_g, tv_g = [12, 28, 35, 16], [10759, 35, 16]
    else:
        reegel = "Pilves/Udune"
        movie_g, tv_g = [878, 80, 18], [10765, 80, 18]

    # Kellaaja mõju (päev vs. hilisõhtu) ja valitud emotsioonid
    lisad = ([9648, 53, 80] if on_hilisõhtu else [12, 35])
    for emo in emotsioonid:
        lisad.extend(EMOTSIOONID.get(emo, []))

    zanrid = lae_zanrid()
    tulemused = []
    try:
        for m_type, g_list in (("movie", movie_g + lisad), ("tv", tv_g + lisad)):
            res = requests.get(
                f"{BASE_URL}/discover/{m_type}",
                params={
                    "api_key": TMDB_API_KEY,
                    "language": "en-US",
                    "sort_by": "popularity.desc",
                    "vote_count.gte": 100,
                    "with_genres": "|".join(str(g) for g in set(g_list)),
                },
                timeout=5,
            )
            if res.status_code != 200:
                raise RuntimeError(f"TMDB soovituste päring ebaõnnestus (HTTP {res.status_code}).")

            for item in res.json().get("results", [])[: limit // 2]:
                genre_ids = item.get("genre_ids", [])
                origin_country = item.get("origin_country", [])
                tyyp = "anime" if 16 in genre_ids and "JP" in origin_country else ("film" if m_type == "movie" else "sari")
                poster_path = item.get("poster_path")
                tulemused.append({
                    "tmdb_id": item.get("id"),
                    "title": item.get("title") or item.get("name"),
                    "media_type": tyyp,
                    "release_date": item.get("release_date") or item.get("first_air_date") or "Teadmata",
                    "rating": round(item.get("vote_average", 0.0), 1),
                    "overview": item.get("overview", "Sünopsis puudub."),
                    "poster_url": f"{POSTER_BASE_URL}{poster_path}" if poster_path else None,
                    "genres": [zanrid[gid] for gid in genre_ids if gid in zanrid][:3],
                })
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"TMDB soovituste viga: {e}") from e

    aeg_txt = "Hilisõhtu" if on_hilisõhtu else "Päev"
    emo_txt = f" | Emotsioonid: {', '.join(emotsioonid)}" if emotsioonid else ""
    return f"Soovitused ({reegel} | {aeg_txt}{emo_txt})", tulemused[:limit]