# SARACOLOR Backend

**Color Your Imagination.**

Python image-processing engine and REST API for the SARACOLOR creative photo editor
(psychedelic grading, experimental colour, retro film). The frontend is built separately in
**Base44** and talks to this service over HTTP/JSON. No UI code lives here.

- FastAPI · OpenCV · Pillow · NumPy · Pydantic · Uvicorn (Python 3.12+)
- Six presets with the exact original configurations (`app/filters/presets.py`)
- Non-destructive: originals are stored untouched, every render starts from the original
- Previews from a cached, downscaled copy; exports from the original-resolution file

## Quick start

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: http://localhost:8000/docs  ·  ReDoc: `/redoc`  ·  OpenAPI JSON: `/openapi.json`
- Tests: `pytest` (76 tests)
- Visual check of all six presets: `python scripts/render_samples.py [photo.jpg] [sheet.png]`

## Configuration (`.env`)

| Variable | Default | Purpose |
|---|---|---|
| `CORS_ORIGINS` | `*` | Comma-separated allowed origins. **Set to your Base44 app URL(s) in production.** |
| `TEMP_DIR` | `./temp` | Temporary image storage |
| `IMAGE_TTL_MINUTES` | `120` | Uploaded images are purged after this idle time |
| `MAX_UPLOAD_MB` | `25` | Max upload size |
| `MAX_IMAGE_DIMENSION` / `MAX_IMAGE_PIXELS` | `12000` / `60000000` | Max side length / megapixels |
| `MIN_IMAGE_DIMENSION` | `16` | Min side length |
| `PREVIEW_BASE_SIZE` | `2048` | Long edge of the cached preview source |
| `MAX_CONCURRENT_RENDERS` | `2` | Parallel renders (memory guard) |

## API

All errors share one shape: `{"error": {"code": "...", "message": "...", "details": ...}}`.
Internal paths and stack traces are never returned.

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Health status |
| `GET /api/filters` | The six presets with their configuration |
| `POST /api/images/upload` | Multipart upload (JPEG/PNG/WebP) → `image_id` + metadata |
| `POST /api/images/{image_id}/preview` | Low-res render (default max 1024px) |
| `POST /api/images/{image_id}/export` | Full-resolution render as PNG/JPEG/WebP |

### Render request body (preview & export)

```json
{
  "filter": "Psychedelic Dream",
  "intensity": 85,
  "adjustments": {
    "brightness": 110, "contrast": 120, "saturation": 160,
    "temperature": 10, "grain": 30, "vignette": 20,
    "tint": "#FF38D1", "shadowTint": "#8B2EFF", "highlightTint": "#FFE45C"
  }
}
```

- `filter`: preset name or id (`"Acid Trip"`, `"acid-trip"`), required.
- `intensity` 0–100 (default 100): blends the original (0) with the full effect (100).
- `adjustments`: every field optional; a provided value **replaces** the preset's value
  (same scales as the presets: brightness/contrast 0–200, saturation 0–300, temperature −100…100,
  grain/vignette 0–100, tints as `#RRGGBB`).
- Preview extras: `max_size` (128–2048, default 1024), `format` (`jpeg`|`webp`|`png`, default `jpeg`), `quality`.
- Export extras: `format` (`png`|`jpeg`|`webp`, default `png`), `quality` (JPEG/WebP).
- Add `?encoding=base64` to get JSON `{ "image": "data:image/...;base64,...", "width", "height", "media_type", "filter" }`
  instead of raw bytes.

### Examples

```bash
# 1. Upload
curl -F "file=@photo.jpg" http://localhost:8000/api/images/upload
# {"image_id":"9f1c...","format":"jpeg","width":4032,"height":3024,...}

# 2. Preview (binary JPEG)
curl -X POST http://localhost:8000/api/images/9f1c.../preview \
  -H "Content-Type: application/json" \
  -d '{"filter":"Acid Trip","intensity":80,"adjustments":{"saturation":160,"grain":10}}' \
  -o preview.jpg

# 3. Export at original resolution
curl -X POST http://localhost:8000/api/images/9f1c.../export \
  -H "Content-Type: application/json" \
  -d '{"filter":"Retro Sunset","format":"jpeg","quality":92}' \
  -o saracolor-retro-sunset.jpg
```

Response headers on image responses: `Content-Disposition`, `X-Image-Width`, `X-Image-Height`, `X-Filter`.

## How the engine works (`app/filters/`)

Pipeline per pixel, in float32: **temperature → brightness → contrast → saturation → main tint →
shadow/highlight grading → vignette → film grain → intensity blend.**

- **Temperature**: opposing red/blue gains.
- **Saturation**: chroma scaled around each pixel's luma, so brightness is preserved.
- **Main tint**: brightness-neutral multiplicative tint (colour normalised by its luma).
- **Shadow / highlight grading**: smoothstep luminance masks; shadows get a hue push plus a slight lift
  toward the shadow colour, highlights get a hue push. Masks are based on Rec.601 luma.
- **Vignette**: elliptical radial falloff that follows the frame, using global coordinates.
- **Grain**: soft frame-relative clumps (defined on a 1024px lattice) plus fine per-pixel noise,
  weighted toward mid-tones. Seeded per image, so preview and export have the same character.
- **Memory**: images are processed in horizontal strips (~1.5 MP), so peak RAM stays modest
  (≈630 MB for a 35 MP export in testing). Previews use a cached 2048px copy and never re-decode the original.

Other behaviour: EXIF orientation is applied; EXIF/ICC metadata is not carried into exports (privacy);
PNG/WebP transparency is preserved, and JPEG exports flatten transparency onto white.

## Base44 integration

1. **Deploy** this service somewhere with a public **HTTPS** URL (Render, Railway, Fly.io, a VPS behind
   Caddy/nginx, ...). Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
   Run **one instance** (or a shared volume for `TEMP_DIR`), because MVP storage is local to the instance.
2. **Set `CORS_ORIGINS`** to your Base44 app origin(s), e.g. `https://your-app.base44.app,https://yourdomain.com`.
3. In Base44, store the API base URL (e.g. `https://api.yourdomain.com`) as an app setting/secret
   and call the endpoints below from the frontend or from Base44 backend functions.
4. Typical editor flow:
   1. `GET /api/filters` on load to build the preset list (names, tints, defaults for slider start values).
   2. On image select: `POST /api/images/upload` (multipart, field name `file`), keep `image_id`.
   3. On every control change: `POST .../preview` (debounce ~150–300 ms, cancel in-flight requests).
   4. On "Download": `POST .../export`, save the returned blob.
   5. If the API returns `image_not_found`, the image expired: re-upload and retry.

Client helper (API calls only, no UI):

```js
const API = "https://api.yourdomain.com";

export async function uploadImage(file) {
  const body = new FormData();
  body.append("file", file);
  const r = await fetch(`${API}/api/images/upload`, { method: "POST", body });
  if (!r.ok) throw (await r.json()).error;
  return r.json();                              // { image_id, width, height, ... }
}

export async function renderPreview(imageId, settings, signal) {
  const r = await fetch(`${API}/api/images/${imageId}/preview`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings), signal,     // { filter, intensity, adjustments }
  });
  if (!r.ok) throw (await r.json()).error;
  return URL.createObjectURL(await r.blob());  // use as <img src>; revoke when replaced
}

export async function exportImage(imageId, settings, format = "png") {
  const r = await fetch(`${API}/api/images/${imageId}/export`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...settings, format }),
  });
  if (!r.ok) throw (await r.json()).error;
  return r.blob();
}
```

Error codes: `unsupported_format` (415), `corrupted_image` (422), `empty_file` (400), `file_too_large` (413),
`image_too_large` / `image_too_small` (422), `image_not_found` (404), `unknown_filter` (422, lists valid names),
`validation_error` (422, per-field details), `internal_error` (500).

## Project layout

```
app/main.py                 app factory, CORS, lifespan purge task
app/config.py, errors.py    env settings, consistent error responses
app/api/routes.py           the five endpoints
app/schemas/filter_schema.py request/response models
app/filters/                presets, adjustments, color_grading, vignette, film_grain, engine
app/services/storage.py     StorageBackend interface + LocalTempStorage
app/services/image_processor.py  validation, decode/encode, preview/export orchestration
tests/                      76 tests (engine, presets, API)
```

## Roadmap hooks (not in the MVP)

- **Storage**: implement `StorageBackend` for S3/GCS and pass it to `ImageProcessor`.
- **Presets**: the `FilterPreset` model + `resolve_params()` are the seam for premium packs, user presets
  and a marketplace; `render_array()` is pure and reusable for batch jobs and video frames.
- **Accounts/subscriptions**: add auth as a FastAPI dependency on the router; ids and storage are already per-image.
- **Public deployment**: add rate limiting and authentication before exposing the API broadly.
