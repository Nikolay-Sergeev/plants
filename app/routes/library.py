from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from app.auth import current_user
from app.database import db, feature_on
from app.library import LIBRARY, care_suggestion
from app.library import SOURCE as LIBRARY_SOURCE
from app.services.identification import PLANTNET_RESULTS, plantnet_identify, plantnet_key
from app.services.photos import read_photo_upload

router = APIRouter()


@router.get("/api/library")
def library(request: Request):
    current_user(request)
    return {"source": LIBRARY_SOURCE, "plants": LIBRARY}


@router.get("/api/identify")
def identify_status(request: Request):
    current_user(request)
    return {"configured": bool(plantnet_key())}


@router.post("/api/identify")
async def identify_photo(request: Request, photo: UploadFile = File(...)):
    current_user(request)
    key = plantnet_key()
    if not key:
        raise HTTPException(404, "Photo identification isn't set up on this server. Add PLANTS_PLANTNET_API_KEY to the compose file; see the readme.")
    data, ext = await read_photo_upload(photo)
    payload = await run_in_threadpool(plantnet_identify, data, ext, key)
    suggestions = []
    for result in payload.get("results", [])[:PLANTNET_RESULTS]:
        species = result.get("species") or {}
        scientific = species.get("scientificNameWithoutAuthor") or species.get("scientificName") or ""
        if not scientific:
            continue
        genus = (species.get("genus") or {}).get("scientificNameWithoutAuthor") or ""
        family = (species.get("family") or {}).get("scientificNameWithoutAuthor") or ""
        suggestions.append({
            "scientific": scientific,
            "common": (species.get("commonNames") or [""])[0],
            "score": round((result.get("score") or 0) * 100),
            "genus": genus,
            "family": family,
        })
    with db() as c:
        suggest = feature_on(c, "care_suggestions")
    for s in suggestions:
        s["care"] = care_suggestion(s["scientific"], s["genus"], s["family"]) if suggest else None
    return {"suggestions": suggestions}


@router.get("/api/care-suggestion")
def care_suggestion_endpoint(request: Request, species: str = "", genus: str = "", family: str = ""):
    current_user(request)
    return {"care": care_suggestion(species, genus, family)}
