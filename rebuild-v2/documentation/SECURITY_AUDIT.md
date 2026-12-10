# Security Audit Report — ENTC Timetable Automation V2

**Scope:** `rebuild-v2/` (FastAPI backend + Next.js frontend).  
**Important Note:** No software system is 100% immune to compromise; this report documents implemented controls, verified scan results, and remaining operational risks honestly.

---

## 1. Remediations Implemented in V2 (vs. V1 Baseline)

| Area | V1 Weakness | V2 Control Implemented | File Reference |
|---|---|---|---|
| **Password Hashing** | PBKDF2-HMAC-SHA256 (100k iterations) + hardcoded `"admin123"` seed | **Argon2id** (`argon2-cffi`, `time_cost=2`, `memory_cost=65536`) + `INITIAL_ADMIN_PASSWORD` env var (no default password created in `production`) | `backend/app/core/security.py`, `backend/app/services/seed_service.py` |
| **JWT & Secrets** | Hardcoded `SECRET_KEY` fallback; 12h static JWT | Production requires `SECRET_KEY` >= 32 chars (fails fast on startup); 30-min access tokens + 7-day rotating refresh tokens | `backend/app/core/config.py`, `backend/app/api/routes/auth.py` |
| **Token Revocation** | Process-local `set()` wiped at 4,096 entries or restart | **Database-persisted `revoked_tokens`** table keyed by indexed `jti` with opportunistic expiry cleanup | `backend/app/models/system.py`, `backend/app/api/deps.py` |
| **Brute-Force Protection** | Unlimited login attempts | Sliding-window `LoginRateLimiter` (`10` attempts / `60s` per `IP:username` -> HTTP `429`) | `backend/app/core/security.py`, `backend/app/api/routes/auth.py` |
| **CORS & Swagger** | `allow_methods=["*"]`, `allow_headers=["*"]`, docs always exposed | Explicit method allowlist (`GET, POST, PUT, PATCH, DELETE, OPTIONS`), header allowlist (`Authorization, Content-Type`), `/docs` disabled when `ENVIRONMENT=production` | `backend/app/main.py` |
| **Excel Formula Injection** | Unescaped user/DB strings written into Excel cells | `sanitize_excel_value()` prepends `'` to strings starting with `=`, `+`, `-`, `@`, `\t`, or `\r` (verified by `test_v2_export.py`) | `backend/app/services/exporter.py` |
| **Frontend XSS / Storage** | 12h JWT stored in `localStorage` | Zero `dangerouslySetInnerHTML`, `eval()`, or `innerHTML` calls (verified via codebase grep); access token stored in `sessionStorage` | `frontend/src/lib/api.ts` |

---

## 2. Verified Findings & Remaining Risks

### Medium Severity
1. **Transitive `postcss` Advisory inside `next@15.5.29` (`npm audit`):**
   - `npm audit` inside `rebuild-v2/frontend/` reported **2 vulnerabilities (1 moderate, 1 high)** stemming from `postcss <= 8.5.22` nested under `next` (`GHSA-qx2v-qp2m-jg93`, `GHSA-6g55-p6wh-862q`, `GHSA-fxqj-rqcc-2cmp`, `GHSA-r28c-9q8g-f849`).
   - Remediation requires a breaking major upgrade (`next@16.5.1`). Exposure is limited because CSS is compiled at build time from trusted local source files rather than untrusted user CSS.
2. **In-Memory Login Rate Limiter Scope:**
   - `LoginRateLimiter` stores attempt counters in process memory. On multi-worker deployments (`uvicorn --workers > 1`) or horizontal replicas, rate limits are per-worker rather than shared (Redis-backed limiting is recommended for multi-instance production).
3. **Browser Token Storage (`sessionStorage`):**
   - Storing access tokens in `sessionStorage` improves tab-isolation over `localStorage`, though `HttpOnly; Secure; SameSite=Lax` cookies remain safer against potential XSS if third-party scripts are ever introduced.

### Low Severity
4. **Upload Handling Bounds:**
   - `settings.MAX_UPLOAD_MB` (`10 MB`) is configured in `config.py`. Any future Excel upload route added to V2 must explicitly check `Content-Length` / streamed byte counts and ZIP magic headers before passing bytes to `openpyxl`.
5. **Production Deployment Discipline:**
   - `ENVIRONMENT=production`, a 32+ character `SECRET_KEY`, and `INITIAL_ADMIN_PASSWORD` must be supplied via deployment environment variables; `.env` is excluded from Git via `.gitignore`.
