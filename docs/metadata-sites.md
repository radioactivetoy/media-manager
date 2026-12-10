# Metadata sites and API keys

| Site | Covers | Key | Notes |
|---|---|---|---|
| **TMDB** | movies and TV | free | Best all-round choice. Posters, fanart, episode stills, many languages. |
| **TheTVDB** | TV (and movies) | paid project key, or user key + PIN | Best episode ordering for long-running and anime shows. |
| **TVmaze** | TV | none | Works with no setup. Good for current shows and daily shows (by air date). |
| **Trakt** | movies and TV | free Client ID | Good IDs and ratings, no artwork (add Fanart.tv). |
| **OMDb** | movies and TV (IMDb data) | free, 1,000 lookups a day | IMDb ratings; low-resolution posters only. |
| **AniList** | anime | none | Absolute episode numbers. Use it from the Change dialog for anime batches. |
| **Fanart.tv** | artwork only | free | Adds clear logo, clear art, banner, landscape and better posters to any site's match. |

## Which site is used

Settings has one choice for **Movies from** and one for **TV shows from**. **Automatic** takes the first site
that has a key:

- movies: TMDB, TheTVDB, Trakt, OMDb
- TV: TMDB, TheTVDB, TVmaze (needs no key, so TV always has a site)

Without any movie key, movies can't be looked up (the demo falls back to its offline catalog). The **Change**
dialog lets you search any ready site for one title.

## Getting the keys

- **TMDB:** create an account at themoviedb.org → Settings → API → request a Developer key (personal use).
  Paste either the *API Key* (v3) or the *API Read Access Token* (v4).
- **TheTVDB:** thetvdb.com/api-information. A user-supported key also needs your subscriber PIN in the PIN field.
- **Trakt:** trakt.tv/oauth/applications → New application (redirect URI `urn:ietf:wg:oauth:2.0:oob`) → copy the
  Client ID.
- **OMDb:** omdbapi.com/apikey.aspx → free tier → the key arrives by email and must be activated from it.
- **Fanart.tv:** fanart.tv/get-an-api-key (personal key).

After entering keys press **Check keys** in Settings: each site is tried with a known title and the answer says
which keys work.

## How Fanart.tv finds artwork

Fanart.tv looks movies up by TMDB or IMDb ID, and shows by TheTVDB ID. So:

- Movies get Fanart.tv art when matched on TMDB, TheTVDB, Trakt or OMDb (all give one of those IDs).
- Shows get it from TMDB, TheTVDB, TVmaze or Trakt when the site knows the show's TheTVDB ID (almost always).
- The offline demo catalog has no real IDs, so it never gets Fanart.tv art.

**Details** on a title says why artwork is missing when it is.

## Picking other images

TMDB, TheTVDB and TVmaze list every poster and background they have for a title, and Fanart.tv adds its own.
All of them are asked for every title, whichever site it was matched on, as long as the site is set up and the
title has an id it understands. Details lets you choose any of them per title; see [Choosing artwork](user-guide.md#choosing-artwork).

## Why not AniDB

AniDB's API needs a registered client and bans clients that query too fast, which a bulk sorter easily does.
AniList covers the same anime and needs no key.
