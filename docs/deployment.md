# Deploying to Vercel

Two Vercel projects from the same GitHub repository:

| Project | Root directory | What it is | Settings that matter |
|---|---|---|---|
| `ecommercelens-analytics` | `analytics-service` | Flask API: data, AI pipeline, exports | `vercel.json` (function limits), `.python-version` (3.13), cleaned data in `processed/` |
| `ecommercelens` | `frontend` | React dashboard (static) | `vercel.json` (Vite build, SPA routing) |

## 1. Analytics service (Flask)
1. Vercel → **Add New… → Project** → import `Owes-Shubho/ECommerceLens`.
2. **Project name** `ecommercelens-analytics` · **Root Directory** `analytics-service` (Framework: Flask is detected).
3. **Environment Variables**:
   - `OPENROUTER_API_KEY` = your key
   - `LLM_MODEL` = `google/gemma-4-31b-it:free`
   - `LLM_FALLBACK_MODELS` = `google/gemma-4-26b-a4b-it:free,z-ai/glm-5.3:free,openrouter/free`
   - `DATA_SOURCE` = `parquet`
   - `CORS_ORIGINS` = the frontend address from step 2 (add it after step 2, then redeploy)
4. Deploy, then open `https://<analytics-address>/health`: it should show `"dataSource": "parquet"` and 138,116 orders.

## 2. Frontend (React)
1. **Add New… → Project** → the same repository again.
2. **Project name** `ecommercelens` · **Root Directory** `frontend` (Framework: Vite).
3. **Environment Variable** `VITE_ANALYTICS_URL` = the analytics address from step 1, without a trailing slash.
4. Deploy and open the address.

## 3. Connect them
In the analytics project set `CORS_ORIGINS` to the frontend address (e.g. `https://ecommercelens.vercel.app`),
then **Deployments → ⋯ → Redeploy**. The header should show "Real data · 138,116 orders".

## Notes
- Every push to `main` deploys to production; pushes to `development` get preview addresses.
- Free Hobby plan: functions run up to 300 s, 2 GB memory, 4.5 MB per request/response. The Python
  bundle (pandas, numpy, pyarrow, python-docx, fpdf2 and the data) is about 360 MB of the 500 MB limit.
- The first request after a quiet period starts a new instance and loads the data (a few seconds).
  Open the site a minute before a demo.
- Conversation memory and the AI request log are kept in memory per instance, so they can reset
  between requests on Vercel. They move to MongoDB with the Express API.
- Self-hosted models (LM Studio) are not reachable from Vercel; use OpenRouter models there.
- The cleaned, anonymised Parquet files are committed in `analytics-service/processed`; the raw CSVs
  stay out of git. Rebuild them with `python -m data.cleaner` after changing the cleaning steps.
