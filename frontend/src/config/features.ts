/**
 * Global Application Configuration & Feature Flags
 * 
 * ============================================================================
 * FEATURE_FLAGS.ENABLE_QUOTA_LIMITS:
 * ============================================================================
 * - When `false` (CURRENT):
 *     1. All quota limits are bypassed. Every user (Member, Manager, Admin) has
 *        100% full, unrestricted visibility and claim access to every lead.
 *     2. The "MONTHLY DISCOVERY ALLOWANCE" limit ribbon at the top is hidden.
 *     3. No quota alert popups or deduction blocks.
 * 
 * - When `true` (TO RESTORE LATER):
 *     1. Monthly quota limits (50 Low / 10 Standard / 5 Premium) are enforced.
 *     2. The discovery allowance ribbon and per-tier badge counters are displayed.
 * 
 * To revert back to the limited quota model anytime, simply change `false` to `true` below!
 *
 * ============================================================================
 * FEATURE_FLAGS.ENABLE_NZ_LEADS:
 * ============================================================================
 * - Controlled via `NEXT_PUBLIC_ENABLE_NZ_LEADS` env var in Vercel / .env.
 * - When `false` (DEFAULT): New Zealand leads are hidden across the portal,
 *   exports, manager tracking, and /api/v1/leads while the NZ harvester keeps
 *   collecting them silently in Postgres.
 * - To show NZ leads later: set `NEXT_PUBLIC_ENABLE_NZ_LEADS=true` in Vercel
 *   and redeploy (no code changes needed).
 */
export const FEATURE_FLAGS = {
  ENABLE_QUOTA_LIMITS: false,
  ENABLE_NZ_LEADS: process.env.NEXT_PUBLIC_ENABLE_NZ_LEADS === "true",
} as const;
