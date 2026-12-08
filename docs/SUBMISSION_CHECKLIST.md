# Submission checklist

Do these in order. Items marked (you) need your accounts or your hands; nothing here has been done for you.

## 1. Run it once with real keys (you)
- [ ] Copy `.env.example` to `.env`; set `MAPBOX_TOKEN` and keep `DJANGO_DEBUG=1`. Copy `frontend/.env.example` to `frontend/.env` and set `VITE_MAPBOX_TOKEN` (public `pk.` token).
- [ ] Start the backend and frontend (README, "Run it locally").
- [ ] Run a long trip (Denver to Chicago) and a short one. Check: up to three routes (or a note that fewer exist), the selected route changes colour along its length, checkpoint popups show ETA and wind/rain/snow, the heatmap slider moves smoothly, and the Network tab shows no requests while dragging.
- [ ] Open the Network tab on the analyze call: the response should be small (a few hundred KB at most) and `content-encoding: gzip`.
- [ ] If anything looks wrong, fix it before deploying. This is the first real test of the live services.

## 2. Final local checks (you)
```bash
cd backend  && pip install -r requirements-dev.txt && ruff check . && pytest -q
cd frontend && npm ci && npx tsc --noEmit && npm test && npm run build
```
- [ ] All green.

## 3. GitHub (you)
```bash
git init
git add .
git status                      # confirm no .env, node_modules, .venv or db.sqlite3 are listed
git ls-files | grep -E "(^|/)\.env$" || echo "no .env committed"
git commit -m "Weather-aware truck routing"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```
- [ ] CI is green on GitHub (backend: lint, check, tests; frontend: tests, build).
- [ ] Commit in meaningful steps if you can; reviewers read the history.

## 4. Deploy (you)
- [ ] **API on Render**: create a Blueprint from `render.yaml`. Set `MAPBOX_TOKEN` (a server token) and `CORS_ORIGINS` (your Vercel URL, no trailing slash). `DJANGO_SECRET_KEY` is generated for you.
- [ ] Open `https://<render-url>/api/health/`: expect `{"status":"ok"}`.
- [ ] **UI on Vercel**: root directory `frontend`; set `VITE_API_URL=https://<render-url>/api` and `VITE_MAPBOX_TOKEN` (public token). Redeploy after changing either.
- [ ] In the Mapbox dashboard, restrict the public token to your Vercel URL.
- [ ] Smoke test the hosted app end to end on a desktop and a phone-sized window.
- [ ] Free Render instances sleep: open `/api/health/` a minute before recording or submitting.

## 5. Documentation (you)
- [ ] Add a screenshot at `docs/screenshot.png` and fill the three placeholders at the top of the README (live URL, API URL, Loom URL).
- [ ] Reread the README "Assumptions" and "Known limitations" so you can discuss them.

## 6. Loom (you)
- [ ] Follow `docs/loom-script.md` (target 8 minutes, limit 5 to 10). Spend most of the time on the code tour.
- [ ] Live weather is not repeatable. If no route shows a load-weight difference that day, show `test_load_weight_flips_recommendation` instead.

## 7. Submit
- [ ] Repository link, hosted app link, Loom link.
- [ ] Mention, if asked: Tailwind was not used (plain CSS), routing uses Mapbox's car profile scaled for trucks, and what was verified live versus mocked (see `docs/AUDIT.md`).
