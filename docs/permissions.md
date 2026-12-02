# Role and permission matrix

**Audience:** anyone reasoning about who can do what, or debugging a 403.

Authorization is enforced by the central matrix in
`backend/security/rbac.py`, FastAPI permission dependencies, and permission
checks inside privileged services. Streamlit uses the same matrix only to hide
unavailable actions; UI visibility is not a security boundary.

| Capability | Viewer | Analyst | Detection Engineer | Admin |
| --- | --- | --- | --- | --- |
| Read dashboard, events, alerts, cases, activities, detection rules/runs, and existing AI results | Yes | Yes | Yes | Yes |
| Mutate alerts/cases, links, and analyst activities | No | Yes | No | Yes |
| Request alert AI triage, case Q&A, or report generation | No | Yes | No | Yes |
| Validate, test, create, update, or execute detection rules | No | No | Yes | Yes |
| Test/sync integrations or view integration operational details | No | No | No | Yes |
| Manage users, roles, activation, and sessions | No | No | No | Yes |
| Read audit events (introduced in Phase 6 Step 4) | No | No | No | Yes |

Unauthenticated requests to protected routes receive `401 Authentication required.`
before resource lookup. `POST /auth/demo-session` is the public exception when
`PUBLIC_DEMO_ENABLED=true`; it can issue a session only for the pre-provisioned,
active `demo-visitor` Viewer. That role has `READ_SOC` permission only. The
session is rate limited, time limited, and cannot mutate SOC records or request AI.
Authenticated users without a declared permission receive
`403 Insufficient permission.` before resource lookup. Role changes and user
disablement revoke the target user's live sessions, and the final active Admin
cannot be demoted or disabled.

`make setup` provisions `demo-visitor` with a random, undisclosed password and the
Viewer role. The public session endpoint never accepts a username or role from the
caller, so visitors cannot choose a more privileged identity. The visitor session
uses the same idle and absolute expiry limits as password sign-ins.

## Related

- [docs/architecture.md](architecture.md) — where authorization is enforced
- [docs/api-security.md](api-security.md) — request boundaries and abuse controls
- [docs/threat-model.md](threat-model.md) — the threats this matrix addresses
- [docs/demo.md](demo.md) — which role performs which demo step
