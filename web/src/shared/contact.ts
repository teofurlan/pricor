/**
 * Public contact channel for the hosted Pricor site.
 * Shared by the landing page, footer, legal pages (#205, #206) and future error links.
 */

export const CONTACT_EMAIL = "contacto@pricor.com.ar";

/** Builds a `mailto:` URL for the public contact channel, with an optional subject line. */
export function contactMailto(subject?: string): string {
  if (!subject) return `mailto:${CONTACT_EMAIL}`;
  return `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(subject)}`;
}
